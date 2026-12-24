"""Bounded streaming Content-Encoding reader for authenticated catalogue imports."""
import http.client
import time
import zlib

try:
    import brotli as _brotli
except ImportError:  # identidade/gzip seguem; br vira retry identity no chamador
    _brotli = None

from catalog_limits import check_limit, log_limit


class CatalogEncodingReader:
    """Expose bounded read/readline without hiding compressed HTTP byte counts.

    The caller still owns the connection and HTTP safety checks. The optional
    expected length is the HTTP representation's length, never an expanded size.
    The parser must consume the stream to EOF before publishing its staging data.
    """

    CHUNK = 16_384

    def __init__(self, stream, encoding, *, expected=None, max_bytes, max_line,
                 max_wire_bytes=None, seconds=None, clock=None, stage='m3u'):
        mode = (encoding or 'identity').strip().lower()
        if mode not in ('identity', 'gzip', 'deflate', 'br') or mode == 'br' and _brotli is None:
            raise ValueError('Codificação de catálogo não suportada')
        self.stream = stream
        self.mode = mode
        self.expected = expected if type(expected) is int and expected >= 0 else None
        self.received = 0
        self.decoded = 0
        self.max_bytes = max_bytes
        self.max_wire = max_bytes if max_wire_bytes is None else max_wire_bytes
        self.max_line = max_line
        self.stage = stage
        if self.expected is not None:
            check_limit(stage+'_wire_bytes', self.expected, self.max_wire, 'bytes', stage=stage)
        self.clock = clock or time.monotonic
        self.seconds = seconds
        self.deadline = self.clock()+seconds if seconds is not None else None
        self._raw_eof = False
        self._eof = False
        self._inflater = None
        self._input = b''
        self._buffer = bytearray()
        self._br_drain = False
        self._begin = 0

    def _check_time(self):
        if self.deadline is not None and (now := self.clock()) > self.deadline:
            log_limit('response_seconds', now-self.deadline+self.seconds, self.seconds, 'seconds', stage=self.stage)
            raise ValueError('Tempo limite de importação atingido')

    def _wire_read(self):
        if self._raw_eof:
            return b''
        self._check_time()
        # At a limit, one extra byte distinguishes equality from overflow.
        limit = min(self.CHUNK, self.max_wire-self.received+1)
        try:
            data = self.stream.read(limit)
        except http.client.IncompleteRead:
            raise ValueError('Transferência HTTP incompleta') from None
        self._check_time()
        self.received += len(data)
        check_limit(self.stage+'_wire_bytes', self.received, self.max_wire, 'bytes', stage=self.stage)
        if self.expected is not None and (self.received > self.expected or not data and self.received != self.expected):
            raise ValueError('Transferência HTTP incompleta')
        if not data:
            self._raw_eof = True
        return data

    def _emit(self, data):
        self.decoded += len(data)
        check_limit(self.stage+'_bytes', self.decoded, self.max_bytes, 'bytes', stage=self.stage)
        if self._begin:
            del self._buffer[:self._begin]
            self._begin = 0
        self._buffer.extend(data)

    def _new_inflater(self):
        if self.mode == 'br':
            return _brotli.Decompressor()
        if self.mode == 'gzip':
            return zlib.decompressobj(zlib.MAX_WBITS+16)
        # HTTP deflate is zlib-wrapped (RFC 9110). Some providers send raw
        # DEFLATE; recognize a valid zlib CMF/FLG without expanding twice.
        cmf, flg = self._input[:2]
        wrapped = cmf & 15 == 8 and cmf >> 4 <= 7 and (cmf*256+flg) % 31 == 0
        return zlib.decompressobj(zlib.MAX_WBITS if wrapped else -zlib.MAX_WBITS)

    def _pump(self):
        self._check_time()
        if self.mode == 'identity':
            data = self._wire_read()
            if data:
                self._emit(data)
            else:
                self._eof = True
            return
        if self._inflater is None:
            need = 2 if self.mode == 'deflate' else 1
            while len(self._input) < need and not self._raw_eof:
                self._input += self._wire_read()
            if len(self._input) < need:
                raise ValueError('Catálogo comprimido incompleto')
            self._inflater = self._new_inflater()
        if self.mode == 'br' and self._inflater.is_finished():
            if not self._input:
                self._input = self._wire_read()
            if not self._input:
                self._eof = True
                return
            self._inflater = self._new_inflater()
        if self.mode != 'br' and self._inflater.eof:
            # Trailing bytes must be another valid gzip member (RFC 1952).
            # A single deflate stream must have no trailing data.
            if not self._input:
                self._input = self._wire_read()
            if not self._input:
                self._eof = True
                return
            if self.mode != 'gzip':
                raise ValueError('Catálogo comprimido inválido')
            self._inflater = self._new_inflater()
        if not self._input and not self._br_drain:
            self._input = self._wire_read()
            if not self._input:
                raise ValueError('Catálogo comprimido incompleto')
        try:
            limit = min(self.CHUNK, self.max_bytes-self.decoded+1)
            if self.mode == 'br':
                data = self._inflater.process(b'' if self._br_drain else self._input, limit)
                self._input = b''
                self._br_drain = len(data) >= limit and not self._inflater.is_finished()
            else:
                data = self._inflater.decompress(self._input, limit)
                self._input = self._inflater.unused_data if self._inflater.eof else self._inflater.unconsumed_tail
        except Exception:
            raise ValueError('Catálogo comprimido inválido') from None
        self._emit(data)

    def read(self, limit):
        """Read at most one bounded chunk; consumers must accept short reads."""
        if not isinstance(limit, int) or limit < 0:
            raise ValueError('Leitura de catálogo precisa de limite')
        if not limit:
            return b''
        while self._begin == len(self._buffer) and not self._eof:
            self._pump()
        end = min(len(self._buffer), self._begin+limit)
        result = bytes(self._buffer[self._begin:end])
        self._begin = end
        return result

    def readline(self, limit):
        if not isinstance(limit, int) or limit < 0:
            raise ValueError('Leitura de catálogo precisa de limite')
        limit = min(limit, self.max_line+1)
        if not limit:
            return b''
        scanned = 0
        while True:
            upper = min(len(self._buffer), self._begin+limit)
            end = self._buffer.find(b'\n', self._begin+scanned, upper)
            if end >= 0:
                upper = end+1
                break
            if self._eof or upper-self._begin >= limit:
                break
            scanned = upper-self._begin
            self._pump()
        result = bytes(self._buffer[self._begin:upper])
        self._begin = upper
        return result
