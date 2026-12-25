"""Clientes fixados no topo do painel, por usuário do painel.

A preferência é individual: o Administrador tem os próprios fixados e cada
conta Master/Revenda tem os dela. No acesso delegado ("entrar como
revenda") a identidade efetiva é a conta da revenda, portanto os pins
vistos/alterados são os da revenda visualizada — nunca os do
Administrador, e nada vaza entre contas.

A ordem entre fixados é a ordem em que foram fixados (``id`` crescente);
desafixar e fixar de novo manda o cliente para o fim do grupo fixado.
"""
import sqlite3


def migrate(db):
    db.execute("""CREATE TABLE IF NOT EXISTS panel_client_pins(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        actor_key TEXT NOT NULL,
        client_code TEXT NOT NULL,
        pinned_at INTEGER NOT NULL DEFAULT 0,
        UNIQUE(actor_key,client_code))""")
    cols = {r[1] for r in db.execute('PRAGMA table_info(panel_client_pins)')}
    if 'pinned_at' not in cols:
        db.execute("ALTER TABLE panel_client_pins ADD COLUMN "
                   "pinned_at INTEGER NOT NULL DEFAULT 0")
    try:
        db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS panel_client_pins_unique
            ON panel_client_pins(actor_key,client_code)""")
    except sqlite3.IntegrityError:
        # Duplicidade legada não pode travar o boot; a escrita usa
        # INSERT OR IGNORE e a leitura mantém a primeira posição.
        pass
    db.execute("""CREATE INDEX IF NOT EXISTS panel_client_pins_actor
        ON panel_client_pins(actor_key,id)""")
    # Cliente excluído de verdade ou conta de revenda excluída não deixa
    # pin órfão para trás. Arquivar (lixeira) mantém o pin: ao restaurar,
    # o cliente volta fixado onde estava.
    db.execute("""CREATE TRIGGER IF NOT EXISTS wv_client_pin_device_removed
        AFTER DELETE ON devices BEGIN
        DELETE FROM panel_client_pins WHERE client_code=OLD.code;
        END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS wv_client_pin_account_removed
        AFTER DELETE ON reseller_accounts BEGIN
        DELETE FROM panel_client_pins
        WHERE actor_key='reseller:' || OLD.id;
        END""")


def actor_key(identity):
    """Chave estável do usuário do painel dono da preferência."""
    if identity and identity.get('role') == 'admin':
        return 'admin'
    if identity and identity.get('role') == 'reseller' \
            and type(identity.get('id')) is int:
        return 'reseller:%d' % identity['id']
    raise ValueError('Sessão do painel inválida')


def cleanup(db, identity):
    """Remove pins órfãos do ator: cliente sumiu ou saiu do escopo dele.

    Transferir o cliente para outra revenda apaga o pin de quem perdeu o
    acesso (não ressuscita se o cliente voltar depois) e nunca expõe a
    preferência para a nova conta.
    """
    key = actor_key(identity)
    if identity.get('role') == 'admin':
        db.execute("""DELETE FROM panel_client_pins WHERE actor_key=?
            AND client_code NOT IN (SELECT code FROM devices)""", (key,))
    else:
        db.execute("""DELETE FROM panel_client_pins WHERE actor_key=?
            AND client_code NOT IN (
                SELECT d.code FROM devices d
                JOIN client_meta m ON m.code=d.code
                WHERE m.group_id=?)""", (key, identity.get('group_id')))


def pins(db, identity):
    """Mapa código -> posição (id) dos fixados do ator, em ordem."""
    cleanup(db, identity)
    result = {}
    for row in db.execute(
            """SELECT client_code,id FROM panel_client_pins
               WHERE actor_key=? ORDER BY id""", (actor_key(identity),)):
        result.setdefault(row[0], row[1])
    return result


def set_pinned(db, identity, code, pinned, now):
    """Fixa/desafixa de forma idempotente; retorna a posição ou None.

    O chamador confere antes se o ator pode ver o cliente; aqui só a
    preferência do próprio ator é escrita.
    """
    key = actor_key(identity)
    cleanup(db, identity)
    if pinned:
        db.execute("""INSERT OR IGNORE INTO panel_client_pins
            (actor_key,client_code,pinned_at) VALUES (?,?,?)""",
            (key, code, int(now)))
        row = db.execute("""SELECT id FROM panel_client_pins
            WHERE actor_key=? AND client_code=? ORDER BY id LIMIT 1""",
            (key, code)).fetchone()
        return row[0] if row else None
    db.execute("""DELETE FROM panel_client_pins
        WHERE actor_key=? AND client_code=?""", (key, code))
    return None
