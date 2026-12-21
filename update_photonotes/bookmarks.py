"""
update bookmarks database
"""

import os


conn = None

def get_connection():
    # lazy load db connection
    # support for bookmark db is optional, so check if to use
    global conn
    if conn is not None:
        return conn
    if os.getenv("BOOKMARK_DB"):
        import psycopg
        conn = psycopg.connect(os.environ["BOOKMARK_DB"])  # "dbname=test user=postgres"
        return conn
    return None


def update_bookmark_db(image_link, guid_note):
    """ if there is a bookmark for the image, update by setting evernote guid """
    conn = get_connection()
    if conn is None:
        # bypass if without connection
        return

    with conn.cursor() as cur:
        cur.execute("SELECT id, en_guid FROM bookmark_bookmark WHERE site_id=%s AND image_id=%s", [
            image_link['blog_id'], image_link['photo_id'],
        ])
        row = cur.fetchone()
        if row is None:
            return
        elif row[1] == guid_note:
            return
        elif row[1]:
            # different guid??
            row = row

        cur.execute("""UPDATE bookmark_bookmark SET en_guid=%s WHERE id=%s""", [guid_note, row[0]])
    conn.commit()

    return


def finalize():
    global conn
    if conn is not None:
        conn.close()
        conn = None
