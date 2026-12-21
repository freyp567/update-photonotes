"""
encapsulatees information of a photo blog npte

a blog note is expected to have a structure as follows:

    (date last updated)

    images:
    * internal image link
    ...

    more images:
    see:  image info | link to flickr image
    ...

    update info, e.g.
    2023-09-12: #=334,  t=2023-04-08,  u=2023-09-10
    ...
    ---
    Clip-Quelle: (flickr image blog URL)

    (date of update/renewal)
    (date first seen)
    ---
    original blog title
    thunbnail image
    link to blog (should match image blog URL)
    ---
    blog info
    ---
    blog properties (dotted list)
    ---
    Albums:
    * Caminos y huellas | #=120 u=2023-08-26
    ...
    ---
    Galleries:
    (optional list of galleries)

    (date note last updated / renewed)


note that this is the new style format, and that there are variations of this format
currently in use that may or may not be supported

"""

import os
from datetime import datetime, date
from lxml import etree

from .note_utils import Note2
from .conversion import get_note_content
from .utils import get_int_value
from .exceptions import BlogNoteRequiresCleanup

import logging

logger = logging.getLogger('app.blog_info')


class BlogInfo:

    def __init__(self):
        self.note_title = None
        self.guid_note = None
        self.note_updated = None
        self.blog_id = None
        self.user_id = None
        self.date_verified = None  # note: set from database / flickrblog entity, but kept as marker
        self.blog_latest_update = None
        self.images = []
        self.more_images = []
        self.before_images = []
        self.after_images = []
        self.text_at_start = []
        self.text_after_images = []
        self.blog_updates = []
        self.source_url = None
        self.status_xml = []
        self.bloginfo_xml = []
        self.blogdesc_xml = []
        self.properties = []
        self.albums = []  # flickr photosets
        self.galleries = []
        self.timestamp = None
        self.note_tags = None
        self.requires_cleanup = None

    def extract(self, note: Note2, no_errors: bool = False) -> bool:
        self.note_title = note.title

        if not note.title.startswith('[blog] '):
            logger.warning(f"{note.title} - old style title, missing title prefix [blog]")
            # FUTURE: self.requires_cleanup = (f"{note.title}", "prefix_missing", note.en_note.guid, "title prefix missing")

        title2 = note.title.split('|', 1)[1]
        # avoid troubles with exotic user names, e.g. 'P@tH Im@ges | 137473925@N08 | Flickr blog'
        user_id = [info for info in title2.split('|') if '@' in info]
        if len(user_id) == 0:
            self.user_id = None
        elif len(user_id) == 1:
            self.user_id = user_id[0].strip()
        else:
            # e.g. '' @Jarmila | jarmi7d | 53501538@N06 | Flickr blog'
            user_id = user_id[-1]
            assert '@N' in user_id, f"invalid user id: {user_id} in {note.title}"
            self.user_id = user_id

        self.guid_note = note.en_note.guid
        self.note_tags = note.en_note.tagNames
        logger.debug(f"updating blog note {self.note_title!r} ...")
        content = get_note_content(note.en_note.content)
        root = etree.fromstring(content)
        try:

            result = self._extract_blog_info(root, no_errors)
            return result

        except BlogNoteRequiresCleanup as exc:
            logger.error(f"{note.title} - {exc}")  # single line, for easier grepping
            self.requires_cleanup = (f"{note.title}", "cleanup", note.en_note.guid, str(exc))
            return False

        except ValueError as exc:
            logger.error(f"failed to extract blog info from {note.title!r}:\n  {exc}")
            self.requires_cleanup = (f"{note.title}", "ValueError", note.en_note.guid, str(exc))
            return False

        except Exception as exc:
            logger.exception(f"failed to extract blog info from {note.title!r} - {exc}")
            self.requires_cleanup = (f"{note.title}", "Exception", note.en_note.guid, str(exc))
            return False

    def _extract_isodate(self, node: etree.Element) -> datetime:
        if not node.text:
            return None
        value = node.text.strip()
        return self._extract_isodate_text(value)

    def _extract_timestamp(self, value: str) -> datetime:
        try:
            return datetime.strptime(value, "%Y-%m-%dT%H:%M")
        except ValueError:
            return None

    def _extract_isodate_text(self, value: str) -> datetime:
        return datetime.strptime(value, "%Y-%m-%d")

    def _extract_isodate_text_cond(self, value: str) -> datetime | None:
        try:
            return datetime.strptime(value, "%Y-%m-%d")
        except ValueError:
            return None

    def _is_empty(self, node: etree.Element) -> bool:
        subitems = [n for n in node.getchildren() if n.tag not in ('br',)]
        if subitems:
            # there are child elements, so not empty
            return False

        # test text content of node
        text = " ".join(etree.XPath(".//text()")(node))
        text = text.strip()
        return not text

    def _is_marker(self, node: etree.Element, info: str) -> bool:
        subitems = [n for n in node.getchildren() if n.tag not in ('br',)]
        if subitems:
            return False
        text = " ".join(etree.XPath("./text()")(node))
        text = text.strip()
        return text == info

    def _extract_images(self, node: etree.Element) -> None:
        if node.tag != 'ul':
            # old style image list (using sequence of divs => manual fixup
            # or empty image list
            logger.warning(f"missing list of images for blog note {self.note_title}")
            return
        for item in node.getchildren():
            assert item.tag == 'li'
            info = item.getchildren()
            assert len(info) == 1, "expect single div for image list item"
            img_info = self._extract_image_info(info[0])
            self.images.append(img_info)
        return

    def _extract_moreimage(self, node: etree.Element) -> dict:
        image_info = {
            'before': [],
            'after': []
        }
        if node.tag != 'div':
            # DEBUG examine context: xml = self._extract_xml(node.getprevious())
            logger.error(f"extract_moreimage failed, expect <div> but got <{node.tag}>")
            raise BlogNoteRequiresCleanup(f"extract moreimage failed in <{node.tag}>")

        pos = 'before'
        prefix = (node.text or '').strip()
        if prefix.startswith('see:'):
            prefix = prefix[5:].strip()
        elif prefix.startswith('see.'):
            # typing dot instead of colon is common mistake, accept it
            prefix = prefix[5:].strip()
        elif prefix.startswith('see\xa0'):
            # dito cases without colon and dot
            prefix = prefix[5:].strip()
        elif prefix:
            # old style blog notes may come without see: prefix
            # detect some typical typing mistakes - to be corrected manually
            context_text = self._extract_node_text(node)
            if prefix.startswith('see.'):
                raise ValueError(f"expect prefix see:, got {context_text!r}")
            if prefix == '...':
                # dummy from generated blog note - indicates end of section
                return None
            if prefix.startswith('scan '):
                return None
            if prefix.startswith('album '):
                return None
            if prefix.startswith('https://'):
                return None
            if self._extract_isodate_text_cond(prefix[:10]):
                # at start of section with blog updates, no section 'more images'
                return None

            # everything else to finish the more images section
            logger.debug(f"detected non-std prefix in more images section: {prefix!r}")
            return None
        if prefix:
            image_info['before'].append(prefix)

        for subnode in node.getchildren():
            if subnode.tag == 'a':
                image_info.update(self._extract_image_link(subnode))
                pos = 'after'
            elif subnode.tag == 'span':
                # e.g. <span style="color:rgb(0, 0, 0);">see:  sacho2000 189108616@N08 52683468083 .. </span>
                # so strip span
                text = self._extract_node_text(subnode)
                if pos == 'before' and text.startswith('see:'):
                    text = text[5:].strip()
                else:
                    # old style, missing see: prefix
                    text = text.strip()
                image_info[pos].append(text)
            elif subnode.tag == 'b':
                image_info[pos].append(self._extract_xml(subnode))
            elif subnode.tag == 'u' and not subnode.text:
                # blank line tagged from collected faves
                # <u><span style="--en-markholder:true;"><br/></span></u>
                # TODO extract faves / favs / show summary link
                continue
            else:
                # xml = etree.tostring(subnode.parent)  # add utility to mark for subnode
                raise BlogNoteRequiresCleanup(f'troubles with moreimages handling, element {subnode.tag}')

        if 'href' not in image_info:
            if 'before' in image_info:
                # image info without link
                logger.warning(f"missing link for image {image_info['before']}")
                image_info['href'] = None
            else:
                # not an image item
                return None
        return image_info

    def _extract_node_text(self, node: etree.Element):
        text = " ".join(etree.XPath(".//text()")(node))
        return text.strip()

    def _extract_image_link(self, node: etree.Element) -> dict:
        image_info = {}
        assert node.tag == 'a'
        keys = set(node.attrib.keys())
        image_info['href'] = node.attrib['href']
        # anchor text may bewrapped into a <span> element, extract
        image_info['title'] = self._extract_node_text(node)
        keys.discard('href')
        if 'rel' in keys:
            assert node.attrib['rel'] == 'noopener noreferrer'
            keys.discard('rel')
        if 'rev' in keys:
            assert node.attrib['rev'] == 'en_rl_none'
            keys.discard('rev')
        if 'shape' in keys:
            assert node.attrib['shape'] == 'rect'
            keys.discard('shape')
        if 'title' in keys:
            keys.discard('title')
        # all consumed?
        if keys:
            raise ValueError(f"unhandled image anchor attrib: {keys}")
        return image_info

    def _extract_image_info(self, node: etree.Element) -> dict:
        image_info = {
            'before': [],
            'after': []
        }
        assert node.tag == 'div'
        pos = 'before'
        for subnode in node.getchildren():
            if subnode.tag == 'a':
                if pos != 'before':
                    # log self.note_title, ...
                    context = etree.tostring(node).decode()  #TODO generalize context extraction - self._extract_xml(node)
                    raise BlogNoteRequiresCleanup("expect single link per image", context)
                image_info.update(self._extract_image_link(subnode))
                pos = 'after'
            elif subnode.tag == 'span':
                style = subnode.attrib.get('style') or ''
                if pos == 'after' and (style.startswith('--en-highlight:yellow')
                                       or style.startswith('--en-highlight:purple')):
                    # expect image id after link
                    if len(subnode.getchildren()) == 1:
                        subnode = subnode.getchildren()[0]
                        # sometimes, we have doubled spans around image id
                        if subnode.tag != 'span':
                            xml = self._extract_xml(subnode)
                            raise BlogNoteRequiresCleanup(f"unexpected elemeint on image info", xml)

                    if len(subnode.getchildren()) != 0:
                        xml = self._extract_xml(subnode)
                        raise BlogNoteRequiresCleanup(f"images in section before ", xml)
                    image_id = subnode.text.strip()
                    if not image_id.isdigit():
                        logger.error(f"invalid image_id: {image_id!r}")
                    assert 'image_id' not in image_info, "single image_id only"
                    image_info['image_id'] = image_id
                    continue

                # text = " ".join(etree.XPath("./text()")(subnode))
                # passthrough text before / after link
                image_info[pos].append(etree.tostring(subnode))
            elif subnode.tag in ('b', 's', ):
                image_info[pos].append(etree.tostring(subnode))
            elif subnode.tag == 'br':
                # empty list item (does happen)
                continue
            else:
                raise ValueError(f"unhandled element {subnode.tag}")
        return image_info

    def _extract_blog_updates(self, node: etree.Element) -> bool:
        """ extract blog update innfos - and all text between more images """
        assert node.tag == 'div'
        div_text = self._extract_node_text(node)
        try:
            blog_update = self._extract_isodate_text(div_text[:10])
            self.blog_updates.append(div_text)
            return blog_update
        except ValueError:
            logger.debug(f"not a valid isodate: {div_text}")
            return None

    def _extract_xml(self, node: etree.Element) -> str:
        text = etree.tostring(node, encoding='utf-8').decode('utf-8')
        return text

    def _extract_blogprops(self, node: etree.Element) -> None:
        assert node.tag == 'ul'
        for subnode in node.getchildren():
            assert subnode.tag == 'li'
            prop_text = self._extract_node_text(subnode)
            # FUTURE split into key: value
            self.properties.append(prop_text)
        return

    def _extract_albums(self, node: etree.Element) -> None:
        assert node.tag == 'ul'
        for subnode in node.getchildren():
            assert subnode.tag == 'li', "expect list item for album list"
            info = self._extract_node_text(subnode)
            if info == 'No albums':
                logger.info(f"blog without albums")
                return

            # split into parts
            # e.g. 'Blumen Flower | #=379 u=2023-04-22'
            album_parts = info.split('| #')
            if len(album_parts) > 1:
                album_title, album_info = info.split('| #')
            else:
                info = self._extract_node_text(node)
                raise BlogNoteRequiresCleanup(f"failed to extract album info from: {info!r}")
            album_title = album_title.strip()
            if not album_info:
                raise BlogNoteRequiresCleanup(f"missing album info: {info!r}")
            props = album_info.split('|')
            if len(props) > 2:
                raise BlogNoteRequiresCleanup(f"cannot interpret album info: {info!r}")
            if len(props) == 2:
                extras = props[1].strip()
            else:
                extras = ''
            props = '#' + props[0]

            album_info = self._extract_album_item_info(props)
            album_info['title'] = album_title
            if extras:
                # e.g. 'updated: #=-79'
                album_info['extras'] = extras
            self.albums.append(album_info)

        return

    def _extract_galleries(self, node: etree.Element) -> None:
        assert node.tag == 'ul'
        for subnode in node.getchildren():
            assert subnode.tag == 'li'
            info = self._extract_node_text(subnode)
            # FUTURE split into parts
            self.galleries.append(info)
        return

    def _extract_album_item_info(self, value: str) -> dict:
        info = {}
        if not value.startswith('#'):
            raise ValueError(f"format error in album info: {info!r}")

        for prop_item in value.strip().split(' '):
            key, value = prop_item.split('=')
            if key in ('u',):
                value = self._extract_isodate_text(value)
                value = value.date()
            elif key in ('#', 'm'):
                value = get_int_value(value)
            else:
                value = value
            info[key] = value

        return info

    def _extract_albumold_item_info(self, value: str) -> dict:
        info = {}
        keywords = [
            ('photos', '#'),
            ('photo', '#'),
            ('videos', 'm'),
            ('video', 'm'),
            ('views', 'v'),
            ('view', 'v'),
        ]
        value2 = value.replace('\xb7', ' ')
        value2 = value2.replace('and', ' ')
        for keyword, key in keywords:
            if keyword in value2:
                parts = value2.split(keyword)
                if len(parts) != 2:
                    logger.error(f"unable to extract from old album section")
                    raise BlogNoteRequiresCleanup(f"old style album section")
                part0 = parts[0].strip()
                pos = len(part0)
                while pos > 0 and (part0[pos-1].isdigit() or part0[pos-1] in (',', '.')):
                    pos -= 1
                count = part0[pos:]
                if not count.isdigit():
                    # normalize int value
                    count = count.replace(',', '').replace('.', '')
                    assert count.isdigit(), f"unexpected int value: {count} in {value!r}"
                info[key] = int(count)
                part0 = part0[:pos]
                value2 = f"{part0} {parts[1]}".strip()
                if not value2:
                    break
                value2 = value2
        if value2:
            raise BlogNoteRequiresCleanup("unrecognized item in albums section: "
                                          f"{value2} - {value!r}")
        return info

    def _extract_blog_info(self, root: etree.Element, no_errors: bool = False) -> bool:
        """ extract information from content of a blog note """
        section = 'start'
        albumold_title = None
        have_albumsold = False
        have_albumsnew = False
        have_thumbnail = False
        for node in root.getchildren():
            if os.getenv('DEBUG_LOCATION') == self.guid_note :
                # for hard to find locations, output nodes iterated
                logger.info(f"| {section} | {etree.tostring(node)}")

            if node.tag == 'div' and self._is_empty(node):
                # ignore empty divs, they are for readability only
                continue

            # first item we expect is the date of last update
            if self.note_updated is None:
                assert node.tag == "div", "expect first div to hold date of last update"
                self.note_updated = self._extract_isodate(node)
                continue

            if self._is_marker(node, 'see images:'):
                # old style note, should be 'images:' only now  ## FUTURE raise cleanup exception
                logger.warning(f"use of old-style marker 'see images:' in section {section}")
                assert section == 'start', f"images in mode {section}"
                section = 'images'
                continue

            if self._is_marker(node, 'images:'):
                assert section == 'start', f"images in mode {section}"
                section = 'images'
                continue

            if self._is_marker(node, 'more images:'):
                # ignore prefix of section with additional images
                if section == 'start':
                    logger.warning(f"no images in blog note {self.note_title!r}")
                    # happens, sometimes
                elif section != 'moreimages':
                    raise BlogNoteRequiresCleanup(f"more images in section {section}")
                section = 'moreimages'
                continue

            if section == 'start':
                # text before images section
                xml = self._extract_xml(node)
                if node.tag == 'div':
                    self.text_at_start.append(xml)
                    continue
                else:
                    # e.g.  introductory 'images:' not found, e.g. because misspelled (as 'image:')
                    xml = self._extract_xml(node)
                    # TODO generalize logging if cleanup required
                    logger.error(f"unexpected text in {self.guid_note} section {section}: "
                                 f"{self.note_title} \n{xml:.320}")  ##TODO reduce fragment size
                    raise BlogNoteRequiresCleanup(f"unexpected text in section start", xml)

            if section == 'images':
                self._extract_images(node)
                logger.info(f"{len(self.images)} images in {self.note_title}")
                section = 'moreimages'
                continue

            if section == 'moreimages':
                # section is optional, may be skipped
                image_info = self._extract_moreimage(node)
                if image_info is None:
                    section = 'afterimages'
                    # fall through to next section, no continue here
                else:
                    self.more_images.append(image_info)
                    continue

            if section == 'afterimages':
                if node.tag == 'div':
                    updated = self._extract_blog_updates(node)
                    if updated is not None:
                        section = 'blogupdates'
                        # fall through to next section handled below
                    else:
                        # text after image / more image section
                        text_after = self._extract_xml(node)
                        self.text_after_images.append(text_after)
                        continue
                elif node.tag == 'ul':
                    self.text_after_images.append(self._extract_xml(node))
                    continue
                elif node.tag == 'hr':
                    # missing blogupdatges??
                    section = 'status'
                    continue
                else:
                    logger.info(f"unexpected tag (afterimages) {node.tag}")  # what else?

            if section == 'blogupdates':
                if node.tag == 'div':
                    updated = self._extract_blog_updates(node)
                    if updated is None:
                        xml = self._extract_xml(node)
                        raise BlogNoteRequiresCleanup(f"invalid entry in section blogupdates", xml)
                    if not self.blog_latest_update:
                        self.blog_latest_update = updated
                    continue
                elif node.tag == 'hr':
                    section = 'status'
                    continue
                else:
                    node = node

            if section == 'status':
                if node.tag == 'div':
                    div_text = self._extract_node_text(node)
                    src_link = [el for el in node.getchildren() if el.tag == 'a']
                    if src_link:
                        # Clip-Quelle for old style note, ...
                        src_link = src_link[0]
                        self.source_url = src_link.attrib['href']
                    self.status_xml.append(self._extract_xml(node))
                    continue
                elif node.tag == 'hr':
                    section = 'bloginfo'
                    continue
                else:
                    node = node  # to set breakpoint

            if section == 'bloginfo':
                if node.tag == 'div':
                    blog_text = self._extract_xml(node)
                    blog_link = [el for el in node.getchildren() if el.tag == 'a']
                    if blog_link:
                        blog_link = blog_link[0]
                        blog_url = blog_link.attrib['href']
                        logger.debug(f"blog url is {blog_url}")
                        if not blog_url.startswith('https://www.flickr.com/'):
                            # e.g. http://www.facebook.com/pages/Soul-of-Snowdonia-Photographic-Gal
                            raise ValueError(f"bad blog url: {blog_url}")
                        parts = blog_url.split('/people/')
                        if len(parts) != 1:
                            self.blog_id = parts[1].split('/')[0]
                        else:
                            # somethines we have not blog url but url of photostream
                            parts = blog_url.split('/photos/')
                            if len(parts) != 2:
                                raise ValueError("expect flickr url to blog or photo stream")
                            self.blog_id = parts[1].split('/')[0]

                    self.bloginfo_xml.append(blog_text)
                    continue
                elif node.tag == 'en-media':
                    self.bloginfo_xml.append(self._extract_xml(node))
                    if have_thumbnail:
                        raise ValueError('found more than one Thumbnail')
                    have_thumbnail = True
                    continue
                elif node.tag == 'img':
                    raise ValueError("expect en-medium, not img")
                elif node.tag == 'hr':
                    section = 'blogdesc'
                    if not self.blog_id:
                        logger.error(f"could not determine blog id from note")
                    continue

            if section == 'blogdesc':
                if node.tag in ('div', 'h4', 'h3', 'h2', 'ol'):
                    desc_text = self._extract_xml(node)
                    self.blogdesc_xml.append(desc_text)
                    continue
                elif node.tag == 'ul':
                    desc_text = self._extract_xml(node)
                    if '<li><div>First date:' in desc_text:
                        # missing blog properties, so skip section to next
                        section = 'blogprops'
                    else:
                        self.blogdesc_xml.append(desc_text)
                        continue

                elif node.tag == 'hr':
                    # sometimes, there may be more than one <hr> in the description section
                    if node.getnext().tag == 'ul':
                        # detected blog properties list, so end of description
                        section = 'blogprops'
                        continue
                    else:
                        # eliminate empty div
                        if etree.tostring(node.getnext()) != b'<div><br/></div>':
                            self.blogdesc_xml.append(self._extract_xml(node))
                        continue
                else:
                    node = node

            if section == 'blogprops':
                if node.tag == 'ul':
                    self._extract_blogprops(node)
                    continue
                elif node.tag == 'hr':
                    section = 'albums'
                    continue

            if section == 'albums':
                have_albumsnew = True
                if node.tag == 'div':
                    node_text = self._extract_node_text(node)
                    if node_text.startswith("Albums"):
                        continue
                    if node_text == 'No albums':
                        self.albums = None
                        # section = 'galleries'  # dont, albums section is terminated by hr
                        continue

                    # have old style album list
                    have_albumsnew = False
                    section = 'albumsold'

                elif node.tag == 'h4':
                    # have old style album list
                    section = 'albumsold'

                elif node.tag == 'ul':
                    self._extract_albums(node)
                    continue

                elif node.tag == 'hr':
                    section = 'galleries'
                    continue

            if section == 'albumsold':
                have_albumsold = True
                if node.tag == 'div':
                    div_text = self._extract_node_text(node)
                    if div_text == '':
                        albumold_title = None
                        continue  # skip empty lines

                    if div_text == '.':
                        # a single dot on a line indicates end of note
                        section = 'theend'
                        continue

                    if div_text == 'View collections':
                        # ignore
                        continue

                    if div_text in ('Galleries:',):
                        section = 'galleries'

                    if div_text.startswith('Album:'):
                        # ignore line starting with this prefix
                        assert not self.albums, "text {div_text!r} unexpected inside albums list"
                        continue

                    else:
                        album_info = self._extract_albumold_item_info(div_text)
                        if album_info:
                            assert albumold_title is not None
                            album_info['title'] = albumold_title
                            self.albums.append(album_info)
                            albumold_title = None
                            continue

                    if div_text not in ('.',):
                        logger.warning(f"ignored text in old album section: {div_text!r}")
                    continue

                elif node.tag in ('h4',):
                    # title line for album
                    div_text = self._extract_node_text(node)
                    assert albumold_title is None, f"troubles extracting album info (old style), " \
                                                   f"see {albumold_title} | {div_text}"
                    albumold_title = div_text
                    continue

                elif node.tag == 'hr':
                    section = 'galleries'
                    continue

                else:
                    raise ValueError(f"old style album list, unhandled element {node.tag}")

            if section == 'galleries':
                # note this section is optional
                if node.tag == 'div':
                    node_text = self._extract_node_text(node)
                    if node_text.startswith("Galleries"):
                        continue
                    elif node_text.startswith('No galleries'):
                        self.galleries = None
                        section = 'theend'
                        # note no <hr> after 'Galleries' section (or, optional)
                        continue
                    else:
                        # we expect timestamp at end of note
                        section = 'theend'
                elif node.tag == 'ul':
                    self._extract_galleries(node)
                    continue
                elif node.tag == 'hr':
                    section = 'theend'
                    continue

            if section == 'theend':
                if node.tag == 'div':
                    # expect timestamp, date and time note last updated
                    node_text = self._extract_node_text(node)
                    if node_text.startswith('Galleries'):
                        # for a yet unknown reason lxml repeats section # HACK
                        # assert len(self.galleries) > 0 or self.galleries is None
                        raise BlogNoteRequiresCleanup(f"troubles with galleries extraction")
                    if node_text == '.':
                        continue
                    self.timestamp = self._extract_timestamp(node_text)
                    if self.timestamp:
                        continue
                    section = 'afterend'
                elif node.tag == 'ul':
                    # for a yet unknown reason lxml repeats section - see note above (issue with iterwalk??)
                    # assert len(self.galleries) > 0 or self.galleries is None
                    node_text = self._extract_node_text(node)
                    if self.galleries is not None and len(self.galleries) == 0:
                        raise BlogNoteRequiresCleanup(f"detected repeated gallery section")
                    else:
                        # FUTURE: raise BlogNoteRequiresCleanup(...)
                        logger.warning(f"unhandled text in gallery section - {node_text}")
                    continue
                elif node.tag == 'hr':
                    # ignore extra hr before note last updated info
                    continue


            if section == 'afterend':
                xml = self._extract_xml(node)
                raise BlogNoteRequiresCleanup(f'unexpected text at end: {xml}')

            xml = self._extract_xml(node)
            # this can happen for old-style blog notes, with list of albums not formatted as list
            # happens also if note is incomplete, e.g. missing essential parts (list of albums)
            # or status section is missing (e.g. in very old blog notes)
            # the best advice here is to recreate the blog note or clean up the old note
            logger.error(f"unhandled element in section {section}:\n  {xml:.120}")
            if not no_errors:
                raise BlogNoteRequiresCleanup(f"unhandled element in section {section}")

        if not no_errors:
            if have_albumsold:
                raise BlogNoteRequiresCleanup(f"detected old style albums section")
            if not have_albumsnew:
                raise BlogNoteRequiresCleanup(f"missing albums section")
            if not have_thumbnail:
                raise BlogNoteRequiresCleanup(f"missing thumbnail image")
            if not self.properties:
                raise BlogNoteRequiresCleanup(f"missing blog properties (Joined, First date, ...)")
        return True

    def generate(self):
        """ generate html content for a blog note """
        return None  # TODO future
