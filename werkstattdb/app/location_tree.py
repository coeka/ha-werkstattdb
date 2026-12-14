"""Location identities never depend on their path."""
import re

def parent_id(value):
    if value is None or value == "":
        return None
    if type(value) is int and value > 0:
        return value
    if isinstance(value,str) and re.fullmatch(r"[1-9][0-9]*",value):
        return int(value)
    raise ValueError("Ungültiger übergeordneter Lagerort.")

def validate_parent(db,lid,parent,name):
    if not isinstance(name,str) or not name.strip():
        raise ValueError("Lagerortname fehlt.")
    rows={r[0]:(r[1],r[2]) for r in db.execute("SELECT id,name,parent_id FROM locations")}
    seen={lid}
    current=parent
    while current is not None:
        if current in seen:
            raise ValueError("Ein Lagerort kann nicht in sich selbst oder einen Unterlagerort verschoben werden.")
        if current not in rows:
            raise ValueError("Übergeordneter Lagerort existiert nicht.")
        seen.add(current)
        current=rows[current][1]
    if any(i!=lid and p==parent and n.strip().casefold()==name.strip().casefold() for i,(n,p) in rows.items()):
        raise ValueError("Am Ziel existiert bereits ein gleichnamiger Lagerort.")

def move_location(db,lid,parent,expected_parent):
    """Caller owns BEGIN IMMEDIATE; only parent_id is changed."""
    parent=parent_id(parent)
    expected=parent_id(expected_parent)
    row=db.execute("SELECT name,parent_id FROM locations WHERE id=?",(lid,)).fetchone()
    if row is None:
        raise ValueError("Lagerort nicht gefunden.")
    if row[1]!=expected:
        raise ValueError("Lagerort wurde inzwischen verschoben. Bitte neu laden.")
    validate_parent(db,lid,parent,row[0])
    db.execute("UPDATE locations SET parent_id=? WHERE id=?",(parent,lid))
    return {"ok":True,"id":lid,"parent_id":parent}
