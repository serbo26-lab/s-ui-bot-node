"""FAQ migration statements; fresh installations have an intentionally empty root."""

SCHEMA = (
    """CREATE TABLE faq_entries (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        parent_id INTEGER REFERENCES faq_entries(id) DEFERRABLE INITIALLY DEFERRED,
        title_key TEXT NOT NULL UNIQUE REFERENCES content(key),
        body_key TEXT NOT NULL UNIQUE REFERENCES content(key),
        url TEXT,
        enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
        sort_order INTEGER NOT NULL,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        CHECK((id=0 AND parent_id IS NULL AND url IS NULL AND enabled=1)
            OR (id>0 AND parent_id IS NOT NULL)),
        CHECK(id<>parent_id),
        CHECK(url IS NULL OR length(url)>0)
    )""",
    "CREATE INDEX faq_children ON faq_entries(parent_id,sort_order,id)",
    """CREATE TABLE faq_meta (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1),
        revision INTEGER NOT NULL CHECK(revision>0),
        initialized INTEGER NOT NULL CHECK(initialized=1)
    )""",
    "INSERT INTO faq_meta VALUES(1,1,1)",
    "INSERT INTO content(key,text) VALUES('faq.root.title',''),('faq.root.body','')",
    """INSERT INTO faq_entries(id,parent_id,title_key,body_key,url,enabled,sort_order,
        created_at,updated_at) VALUES(0,NULL,'faq.root.title','faq.root.body',NULL,1,0,0,0)""",
    """CREATE TABLE faq_routes (
        route_key TEXT PRIMARY KEY,
        entry_id INTEGER REFERENCES faq_entries(id) ON DELETE SET NULL
    )""",
    """CREATE TRIGGER faq_parent_insert BEFORE INSERT ON faq_entries
    WHEN NEW.parent_id IS NULL OR NOT EXISTS(
        SELECT 1 FROM faq_entries WHERE id=NEW.parent_id AND url IS NULL)
    BEGIN SELECT RAISE(ABORT,'FAQ parent must be an existing page'); END""",
    """CREATE TRIGGER faq_parent_update BEFORE UPDATE OF parent_id ON faq_entries
    WHEN NEW.id=0 OR NEW.parent_id IS NULL OR NOT EXISTS(
        SELECT 1 FROM faq_entries WHERE id=NEW.parent_id AND url IS NULL)
        OR EXISTS(WITH RECURSIVE ancestors(id,parent_id) AS (
            SELECT id,parent_id FROM faq_entries WHERE id=NEW.parent_id
            UNION SELECT e.id,e.parent_id FROM faq_entries e JOIN ancestors a ON e.id=a.parent_id
        ) SELECT 1 FROM ancestors WHERE id=NEW.id)
    BEGIN SELECT RAISE(ABORT,'FAQ parent would break the tree'); END""",
    """CREATE TRIGGER faq_link_update BEFORE UPDATE OF url ON faq_entries
    WHEN NEW.url IS NOT NULL AND (NEW.id=0
        OR EXISTS(SELECT 1 FROM faq_entries WHERE parent_id=NEW.id)
        OR EXISTS(SELECT 1 FROM faq_routes WHERE entry_id=NEW.id))
    BEGIN SELECT RAISE(ABORT,'FAQ link cannot own children or routes'); END""",
    """CREATE TRIGGER faq_root_delete BEFORE DELETE ON faq_entries WHEN OLD.id=0
    BEGIN SELECT RAISE(ABORT,'FAQ root cannot be deleted'); END""",
    """CREATE TRIGGER faq_route_insert BEFORE INSERT ON faq_routes
    WHEN NEW.entry_id IS NOT NULL AND NOT EXISTS(
        SELECT 1 FROM faq_entries WHERE id=NEW.entry_id AND url IS NULL)
    BEGIN SELECT RAISE(ABORT,'FAQ route must target an existing page'); END""",
    """CREATE TRIGGER faq_route_update BEFORE UPDATE OF entry_id ON faq_routes
    WHEN NEW.entry_id IS NOT NULL AND NOT EXISTS(
        SELECT 1 FROM faq_entries WHERE id=NEW.entry_id AND url IS NULL)
    BEGIN SELECT RAISE(ABORT,'FAQ route must target an existing page'); END""",
)
