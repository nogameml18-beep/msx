"""Bounded, asynchronous cache for the selected provider account's expiry."""
import threading
import time


class PlaylistExpiryCache:
    def __init__(self, workers=4, entries=512, success_ttl=300, error_ttl=45):
        self.lock=threading.Lock()
        self.jobs=set()
        self.invalidated=set()
        self.data={}
        self.workers=workers
        self.entries=entries
        self.success_ttl=success_ttl
        self.error_ttl=error_ttl

    def lookup(self, catalog, owner, revision):
        # No upstream, source decryption, or disk access on the HTTP thread.
        key=(catalog,owner,revision)
        with self.lock:
            now=time.monotonic()
            last=self.data.get(key)
            if (not last or last[0]<=now) and key not in self.jobs and len(self.jobs)<self.workers:
                self.jobs.add(key)
                try:
                    threading.Thread(target=self._refresh,args=(key,),daemon=True,
                                     name='playlist-expiry').start()
                except RuntimeError:
                    self.jobs.discard(key)
            # Avoid displaying a formerly valid date after a prolonged outage.
            return last[2] if last and now-last[1]<3600 else None

    def invalidate(self,catalog,owner,revision):
        key=(catalog,owner,revision)
        with self.lock:
            last=self.data.get(key)
            if last:self.data[key]=(float('-inf'),last[1],last[2])
            if key in self.jobs:self.invalidated.add(key)
        self.lookup(catalog,owner,revision)

    def _refresh(self,key):
        catalog,owner,revision=key
        value=None
        success=False
        try:
            source=catalog.direct_source(owner)
            value=(catalog.direct.account_expiry(source[1])
                   if source and source[0]==revision else None)
            success=True
        except Exception:
            # Provider errors can include credentials; never log or serialize them.
            pass
        finally:
            with self.lock:
                now=time.monotonic()
                rerun=key in self.invalidated
                self.invalidated.discard(key)
                if not rerun:
                    old=self.data.pop(key,None)
                    if not success and old:
                        seen,value=old[1],old[2]
                    else:
                        seen=now
                    self.data[key]=(now+(self.success_ttl if success else self.error_ttl),seen,value)
                    while len(self.data)>self.entries:
                        del self.data[next(iter(self.data))]
                self.jobs.discard(key)
            if rerun:self.lookup(*key)
