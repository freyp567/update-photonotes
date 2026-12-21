"""
utilities to handle Flickr objects
"""

import os
from datetime import datetime
from lxml import etree
import flickr_api
from flickr_api.objects import Photo, Person

from . import utils

import logging
logger = logging.getLogger('flickr_utils')


def is_flickr_url(url, suffix='', allow_http=False):
    if url.startswith(f'https://www.flickr.com/{suffix}'):
        return True
    if url.startswith(f'https://flickr.com/{suffix}'):
        return True
    if allow_http:
        if url.startswith(f'http://www.flickr.com/{suffix}'):
            return True
        if url.startswith(f'http://flickr.com/{suffix}'):
            return True
    return False


def get_auth_file():
    script_dir = utils.get_script_dir()
    return script_dir / "session.auth"


def authenticate(use_auth_session=True):
    auth_file = get_auth_file()
    if not auth_file.is_file() or not use_auth_session:
        credentials = get_credentials()
        api_key = credentials['api_key']
        flickr_api.set_keys(
            api_key=api_key,
            api_secret=credentials['api_secret'],
        )
        logger.info(f"authenticated using api_key={api_key!r}")
    else:
        auth_file_path = str(auth_file)
        # see authenticate.py, to save authentication session
        flickr_api.set_auth_handler(
            auth_file_path,
            set_api_keys=True,
        )
        logger.info(f"authenticated using session file {auth_file_path!r}")
    return


def get_credentials():
    """ get credentials, load from .env file """
    # see .utils.load_dotenv for fetching environment variables from .env
    credentials = {
        'api_key': os.environ['API_KEY'],
        'api_secret': os.environ['API_SECRET'],
    }
    return credentials


def get_firstdate(user: Person) -> str:
    value = user.photos_info.get("firstdate")
    if value:
        value = datetime.fromtimestamp(int(value))
        value = value.strftime("%Y-%m-%d")
    else:
        value = "---"
    return value


def get_firstdatetaken(user: Person) -> str:
    value = user.photos_info.get("firstdatetaken")
    if value:
        value = value[:10]
    else:
        value = "---"
    return value


def get_lastupdate(photo: Photo) -> str:
    update = datetime.fromtimestamp(photo.lastupdate)
    return update.isoformat()[:10]


def get_uploaded(photo: Photo) -> str:
    uploaded = datetime.fromtimestamp(int(photo.dateuploaded))
    return uploaded.isoformat()[:10]


def get_taken(photo: Photo) -> str:
    if 'datetaken' not in photo.__dict__:
        return '---'
    photo_taken = photo.datetaken  # APIcall, unless added 'date_taken' to extras
    if photo_taken and len(photo_taken) > 16:
        photo_taken = photo_taken[:16]  # reduce precision
    if photo.takengranularity != 0:
        photo_taken = photo_taken
    if photo.takenunknown == '0':
        photo_taken = photo_taken
    elif photo.takenunknown == '1':
        photo_taken += '?'
    else:
        photo_taken += f' ?/{photo.takenunknown})'
    return photo_taken


def get_license_info(photo: Photo) -> str:
    license_info = {
        '0': 'All Rights reserved',
        '1': 'CC BY-NC-SA 2.0',
        '2': 'CC BY-NC 2.0',
        '3': 'CC BY-NC-ND 2.0',
        '4': 'CC BY 2.0',
        '5': 'CC BY-SA 2.0',
        '6': 'CC BY-ND 2.0',
        '7': 'No Copyright',
        # '8': 'License Type 8',
        '9': 'CC0 1.0 Public Domain',
        '10': 'Public Domain Mark 1.0',
        # 2025-06 new CC version 4 licenses
        '11': 'CC BY 4.0', # https://creativecommons.org/licenses/by/4.0/deed.en
        '12': 'CC BY-SA 4.0', # https://creativecommons.org/licenses/by-sa/4.0/deed.en
        '13': 'CC BY-ND 4.0', # https://creativecommons.org/licenses/by-nd/4.0/deed.en
        '14': 'CC BY-NC 4.0', # https://creativecommons.org/licenses/by-nc/4.0/deed.en
        '15': 'CC BY-NC-SA 4.0', #

        '16': 'CC BY-NC-ND 4.0', # https://creativecommons.org/licenses/by-nc-nd/4.0/deed.en
        #
        #
    }.get(photo.license)
    return license_info


def cleanup_description(desc: str) -> str:
    """ cleanup description of flickr photo """
    desc = desc.replace('\n\n', '<br/>\n')

    # replace HTML style links by markup style ones
    xml = etree.fromstring('<div class="note-description">' + desc + '</div>')
    for anchor in xml.xpath("//a"):
        href = anchor.attrib.get("href")
        link_text =  " ".join(anchor.xpath(".//text()"))
        if not link_text:
            link_text = href
        if link_text == href:
            href = utils.quote_xml(href)
            markup_text = f'<span><br/>[link]({href})<br/></span>'
        else:
            href = utils.quote_xml(href)
            markup_text = f'<span><br/>[{link_text}]({href})<br/></span>'
        try:
            markup_link = etree.fromstring(markup_text)
        except Exception as err:  # XMLSyntaxError
            logger.error(f"failed to transform html anchor to markup link - {err!r}")
        else:
            markup_link.attrib["style"] = "--en-highlight:blue"
            anchor.getparent().replace(anchor, markup_link)

    # get pretty-printed description
    result = etree.tostring(xml,
                            encoding='utf-8',
                            xml_declaration=False,
                            pretty_print=True
                            ).decode('utf-8').strip()
    return result


class CountingAPIcallsCache(flickr_api.cache.SimpleCache):
    """ extension to flickr_api cache: count cache misses """

    def __init__(self, **kwargs):
        self.cache_hit = {}
        self.cache_miss = {}
        super().__init__(**kwargs)

    def reset_counters(self):
        for cache_map in (self.cache_hit, self.cache_miss):
            cache_map.clear()

    def __str__(self):
        info = ""
        keys = set(self.cache_miss.keys())
        keys.update(self.cache_hit.keys())
        keys = sorted(keys)
        info += "cache hits / misses:\n"
        not_shown = 0
        for key in keys:
            cache_misses = self.cache_miss.get(key, 0)
            if cache_misses > 1:
                # show only if per api info only if more than 1 miss, to reduce output
                info += f"  {key}: "
                info += f"{self.cache_hit.get(key, 0)} / "
                info += f"{self.cache_miss.get(key, 0)}\n"
            else:
                not_shown += 1
        if not_shown:
            info += f"({not_shown} API calls with less than 2 hits not shown)\n"
        info += '\n.'
        return info

    # @locking  # reuse locking from base class?
    # assume usage is synchronously / single-threaded, so live without
    def has_key(self, key):
        found = super().has_key(key)

        # track cache miss / hit
        cache_map = self.cache_miss if not found else self.cache_hit
        cache_map['_all'] = cache_map.get('_all', 0) +1

        # determine flickr api method, track per method
        items = key.split('&')
        method = [ item for item in items if item.startswith('method=')]
        method_name = method[0].split('=')[1] if method else 'unknown'
        cache_map[method_name] = cache_map.get(method_name, 0) +1

        return found


