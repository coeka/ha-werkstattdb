"""SQLite snapshots, bounded rotation, staged offline-on-restart restoration."""
import json
import os
import re
import sqlite3
import threading
import uuid
from contextlib import closing
from datetime import datetime,timezone
from pathlib import Path
import shutil

LOCK=threading.RLock()
MAX_BYTES=128*1024*1024
FILE=re.compile(r"(?:daily-\d{4}-\d{2}-\d{2}|(?:manual|before-restore)-\d{8}T\d{6}-[a-f0-9]{8})\.sqlite")

def read_db(path):
    if not Path(path).is_file():raise ValueError("Datenbankdatei fehlt.")
    db=sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro",uri=True,timeout=10)
    db.execute("PRAGMA trusted_schema=OFF")
    return db

def directory(data):
    p=Path(data)/"backups";p.mkdir(mode=0o700,parents=True,exist_ok=True);return p

def schema(db):
    return {(r[0],r[1],r[2] or "") for r in db.execute("SELECT type,name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")}

def check(path,reference=None):
    if Path(path).stat().st_size>MAX_BYTES:raise ValueError("Sicherung größer als 128 MB.")
    with closing(read_db(path)) as db:
        if db.execute("PRAGMA integrity_check").fetchall()!=[("ok",)]:raise ValueError("SQLite-Integritätsprüfung fehlgeschlagen.")
        if db.execute("PRAGMA foreign_key_check").fetchone():raise ValueError("Ungültige Datenbankverknüpfungen.")
        required={"items","locations","item_locations","stock_movements","purchase_orders","purchase_lines","projects"}
        actual={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not required<=actual:raise ValueError("Keine kompatible WerkstattDB-1.0-Sicherung.")
        if reference:
            with closing(read_db(reference)) as ref:
                if schema(db)!=schema(ref):raise ValueError("Sicherung stammt aus einem anderen Datenbankschema. Home-Assistant-Vollsicherung verwenden.")
        return {"ok":True,"articles":db.execute("SELECT COUNT(*) FROM items").fetchone()[0],"locations":db.execute("SELECT COUNT(*) FROM locations").fetchone()[0]}

def snapshot(db_path,data,kind="manual"):
    with LOCK:
        folder=directory(data);now=datetime.now(timezone.utc)
        name=("daily-"+now.date().isoformat() if kind=="daily" else kind+"-"+now.strftime("%Y%m%dT%H%M%S")+"-"+uuid.uuid4().hex[:8])+".sqlite"
        if not FILE.fullmatch(name):raise ValueError("Ungültige Sicherungsart.")
        target=folder/name
        if kind=="daily" and target.exists():return target
        tmp=folder/(".tmp-"+uuid.uuid4().hex)
        try:
            with closing(read_db(db_path)) as source,closing(sqlite3.connect(tmp)) as dest:source.backup(dest)
            os.chmod(tmp,0o600)
            check(tmp)
            os.replace(tmp,target)
        finally:tmp.unlink(missing_ok=True)
        for prefix,keep in (("daily-",7),("manual-",10),("before-restore-",5)):
            files=sorted((p for p in folder.iterdir() if FILE.fullmatch(p.name) and p.name.startswith(prefix)),reverse=True)
            for p in files[keep:]:p.unlink(missing_ok=True)
        return target

def files(data):
    folder=directory(data)
    return [{"name":p.name,"size":p.stat().st_size,"modified":datetime.fromtimestamp(p.stat().st_mtime,timezone.utc).isoformat()} for p in sorted(folder.iterdir(),key=lambda x:x.stat().st_mtime,reverse=True) if p.is_file() and FILE.fullmatch(p.name)]

def locate(data,name):
    if not FILE.fullmatch(name):raise ValueError("Ungültiger Sicherungsname.")
    path=directory(data)/name
    if not path.is_file() or path.is_symlink():raise ValueError("Sicherung nicht gefunden.")
    return path

def stage(db_path,data,name):
    with LOCK:
        src=locate(data,name);info=check(src,db_path)
        pending=Path(data)/"restore.pending.sqlite";tmp=pending.with_suffix(".tmp")
        try:
            shutil.copyfile(src,tmp);os.chmod(tmp,0o600);check(tmp,db_path);os.replace(tmp,pending)
        finally:tmp.unlink(missing_ok=True)
        return dict(info,pending=True)

def accept_upload(db_path,data,stream,size):
    if not isinstance(size,int) or not 0<size<=MAX_BYTES:raise ValueError("Sicherung maximal 128 MB.")
    with LOCK:
        folder=directory(data);tmp=folder/(".upload-"+uuid.uuid4().hex)
        try:
            remaining=size
            with open(tmp,"xb") as f:
                os.chmod(tmp,0o600)
                while remaining:
                    part=stream.read(min(remaining,1024*1024))
                    if not part:raise ValueError("Unvollständige Datei.")
                    f.write(part);remaining-=len(part)
            info=check(tmp,db_path)
            name="manual-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")+"-"+uuid.uuid4().hex[:8]+".sqlite"
            os.replace(tmp,folder/name)
            return dict(info,name=name)
        finally:tmp.unlink(missing_ok=True)

def cancel(data):
    with LOCK:(Path(data)/"restore.pending.sqlite").unlink(missing_ok=True)

def apply_pending(db_path,data):
    # Runs before initialization or any HTTP/Assist listener begins.
    with LOCK:
        pending=Path(data)/"restore.pending.sqlite"
        if not pending.exists():return False
        check(pending,db_path)
        snapshot(db_path,data,"before-restore")
        # No open server database connection; replace via SQLite backup rather than raw WAL copy.
        tmp=Path(data)/("restore-"+uuid.uuid4().hex+".tmp")
        try:
            with closing(read_db(pending)) as src,closing(sqlite3.connect(tmp)) as dst:src.backup(dst)
            check(tmp,db_path);os.chmod(tmp,0o600)
            # Checkpoint old SQLite journal before atomic replacement.
            with closing(sqlite3.connect(db_path,timeout=15)) as old:
                old.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                old.execute("PRAGMA journal_mode=DELETE")
            os.replace(tmp,db_path);pending.unlink()
        finally:tmp.unlink(missing_ok=True)
        return True

def start_daily(db_path,data):
    def run():
        while True:
            try:snapshot(db_path,data,"daily")
            except (OSError,ValueError,sqlite3.Error) as e:print("WerkstattDB: automatische Sicherung fehlgeschlagen:",type(e).__name__,flush=True)
            threading.Event().wait(3600)
    threading.Thread(target=run,daemon=True,name="werkstattdb-backup").start()

def export_data(db):
    # Export all domain tables, not Nextcloud settings/credentials or local add-on options.
    tables=[r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name NOT IN ('app_settings') ORDER BY name")]
    result={}
    for name in tables:
        cur=db.execute('SELECT * FROM "'+name.replace('"','""')+'"');keys=[x[0] for x in cur.description]
        result[name]=[dict(zip(keys,row)) for row in cur]
    return {"format":"werkstattdb-export-v1","created_at":datetime.now(timezone.utc).isoformat(),"tables":result}
