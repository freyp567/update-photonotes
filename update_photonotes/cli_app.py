"""
Implements Update mechanism to create and keep personal photonotes in sync between Evernote and Flickr
"""

import os
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Optional

import pyclip

from .database import PhotoNotesDB
from .authenticate import authenticate_session
from .updater import NotesUpdater
from .note_creator import NoteCreator
from .blog_creator import BlogCreator
from .note_utils import extract_enex_content

import logging
logger = logging.getLogger(__name__)


def get_db_path() -> Path:
    """ get path to evernote-backup created / maintained sqlite database """
    db_path = Path(os.environ["DB_PATH"])
    if db_path.is_dir():
        db_path /= "en_backup.db"
    if not db_path.is_file():
        raise RuntimeError(f"missing evernote-backup database on path {db_path}")
    return db_path


def get_notes_db(db_path: Path) -> PhotoNotesDB:
    logger.info(f"using evernote-backup db from {db_path}")
    return PhotoNotesDB(db_path)


def text_from_clipboard():
    cb_data = pyclip.paste()
    text = cb_data.decode('latin-1')  # TODO default encoding?
    return text


def authenticate(
        options: SimpleNamespace,
        permissions: str,
) -> None:
    """ authenticate user for requested permissions """
    authenticate_session(options, permissions)


def reset_db() -> None:
    """ reset photonotes db """
    db_path = get_db_path()
    try:
        logger.info(f"truncating photo notes in {db_path}")
        PhotoNotesDB(db_path, reset=True)
        logger.info(f"photo notes truncated")
    except Exception as err:
        logger.exception("failed to truncate {db_path}")
    return


def update_db(
        options: SimpleNamespace,
        notebook: str,
) -> None:
    """ update photonotes db from evernote-backup created db """
    db_path = get_db_path()
    options.db_path = db_path
    notes_db = get_notes_db(db_path)

    updater = NotesUpdater(notes_db, options)
    ok = updater.update(notebook)

    if updater.cleanup:
        # generate HTML page, add link to log only
        cleanup_html_path = db_path.parent / "cleanup.html"
        en_uid = "8066241"  # TODO from configuration
        en_shard = "s74"
        nb_id = '1adf17cc-7b03-8bdb-d1c3-c20e9b5e0810'
        html = ['<html><body>']
        logger.info(f"cleanup required for {len(updater.cleanup)} blog notes")
        for note_title, info, note_guid, err_info in updater.cleanup:
            #  generate URL to open note
            # https://dev.evernote.com/doc/articles/note_links.php
            # e.g. evernote:///view/8066241/s74/f9ae684b-345c-411c-a691-364a61bd6a96/4ea58ea9-d385-7c33-4603-c69c1282d87a
            # note_url = f"evernote:///view/{en_uid}/{en_shard}/{note_guid}/{nb_id}"
            # or EN link:  https://www.evernote.com/shard/s74/nl/8066241/1e383490-de07-4032-ba78-00956c5683e6
            note_url = f"https://www.evernote.com/shard/{en_shard}/nl/{en_uid}/{note_guid}"
            html.append(f'<h4>{note_title:.120}</h4>')
            html.append(f'<p>{note_url}</p>')
            html.append(f'<p>{info} - {err_info}</p>')
            html.append(f'<p>.</p>')

            logger.info(f"{note_title:.20}\t{info}\t{note_guid}")
        html.append('</body></html>')
        cleanup_html_path.write_text('\n'.join(html), encoding='utf-8')
        logger.info(f"cleanup report see {cleanup_html_path}")

    if ok is True:
        logger.info("update_db completed.")
    else:
        # allow caller of script to handle error
        sys.exit(1)


def extract_content(enex_path):
    enex_path = Path(enex_path)
    result = extract_enex_content(enex_path)
    logger.info(f"extracted content see {result}")
    return


def create_note(options: SimpleNamespace, flickr_url: Optional[str] = None, ) -> None:
    # to pass configuration dependent options to create handler
    db_path = get_db_path()
    options.db_path = db_path
    notes_db = get_notes_db(db_path)

    url = flickr_url
    if not url:
        url = text_from_clipboard()
        logger.debug(f"use Flickr URL from clipboard: {url!r}")
        if 'https://' not in url:
            raise ValueError(f"expect Flickr URL to be on clipboard")
    elif url == '?':
        # this option was used BEFORE fetching URL from clipboard - what is easier for practical usecases
        # so keep option to ask for URL only for special cases where user does want to explicitly enter URL
        url = input("Enter Flickr URL to create note for:")
        url = url.strip()
        logger.debug(f"use Flickr URL from input {url!r}")
    else:
        logger.debug(f"use Flickr URL specified on commandline: {url!r}")

    if "/people/" in url:
        logger.info(f"creating photonote for user's blog from URL {url!r}")
        ok = BlogCreator(notes_db, options).create_note(url, no_errors=True)
    elif "/photos/" in url:
        logger.info(f"creating photonote for photo from URL {url!r}")
        ok = NoteCreator(notes_db, options).create_note(url)
    else:
        raise ValueError(f"unrecognized or unsupported Flickr URL: {url!r}")

    if ok is True:
        logger.info("create_note completed.")
    else:
        # allow caller of script to handle error
        sys.exit(1)
