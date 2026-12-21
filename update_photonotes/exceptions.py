"""
custom exceptions for update-photonotes
"""


class FlickrImageNotFound(Exception):
    """ could not find Flickr image """


class NoteNotFound(Exception):
    """ note in / from Evernote not found """


class PhotoNoteNotFound(Exception):
    """ photo-note not found """


# candidate for cleanup - no duplicates allowed, currently
# class MultiplePhotoNotes(Exception):
#     """ found more than one photo-note for given search criterias """
#     notes_found = []
#
#     def __str__(self):
#         error_msg = str(self)
#         return error_msg


class BlogNoteRequiresCleanup(Exception):
    """ failed to extract infos from blog note, note requires cleanup """

    def __init__(self, msg, context=None):
        self._context = context
        super().__init__(self, msg)

    def __str__(self):
        error_msg = str(self.args[1])
        # if self._context and getattr(self._note, 'xxx'):  # FUTURE
        #    context_info = extract_context_info(self._context)
        #    return f'cleanup {context_info}: \n{error_msg}'
        if isinstance(self._context, str):
            # experimental
            return "cleanup: " + error_msg + '<br/>' + self._context + '<br/'
        return "cleanup: " + error_msg
