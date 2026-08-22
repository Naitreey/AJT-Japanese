# Copyright: Ajatt-Tools and contributors; https://github.com/Ajatt-Tools
# License: GNU AGPL, version 3 or later; http://www.gnu.org/licenses/agpl.html

"""
Update an open Anki editor without making it reload the note.

Anki's Editor.loadNote()/loadNoteKeepingFocus() rebuild the editor and end with
`focusField()`, which the editor's JavaScript implements as
`element.blur(); element.focus(); moveCaretToEnd()`. `element.focus()` scrolls the field
into view (there is no preventScroll), and `element.blur()` makes the editor send another
`blur:` bridge command, which re-enters whatever asked for the reload in the first place.
One reload can therefore turn into a self-feeding loop that pins the scroll position and
fights Tab. Where a reload is not wanted, push field values with `setFields()` instead --
it touches neither focus nor scroll. The toolbar buttons still use Anki's reload on
purpose: it is what makes their result appear immediately.
"""

import json
import weakref
from typing import Union

from anki.notes import Note
from aqt.editor import Editor

try:
    # Anki 26.08 added a second, Svelte-based editor. editor_did_init passes either one,
    # and NewEditor is not a subclass of Editor.
    from aqt.editor import NewEditor

    AnyEditor = Union[Editor, NewEditor]
except ImportError:  # Anki < 26.08 only has the one editor.
    AnyEditor = Editor

# Not a string annotation: beartype_this_package() type-checks module-level annotated
# assignments at import time and cannot resolve a subscripted forward reference.
_open_editors: weakref.WeakSet[Editor] = weakref.WeakSet()


def track_editor(editor: AnyEditor) -> None:
    """
    Remember an editor so hooks that only receive a Note can find it again.

    Only the legacy Editor is kept: it is the one that emits the `blur:` bridge commands
    this add-on reacts to, and the one whose webview exposes the `setFields()` API that
    push_note_to_editor() drives.
    """
    if isinstance(editor, Editor):
        _open_editors.add(editor)


def find_editor_for_note(note: Note) -> Editor | None:
    """
    Return the editor currently showing this exact note object, if there is one.

    Anki hands editor hooks the editor's own note instance, so identity is the right test.
    """
    for editor in _open_editors:
        if editor.note is note:
            return editor
    return None


def push_note_to_editor(editor: Editor) -> None:
    """
    Reflect the in-memory note's field values in the editor's webview WITHOUT
    reloading the note.

    Unlike Editor.loadNote()/loadNoteKeepingFocus(), this does not rebuild the
    editor or move focus. loadNote(focusTo=0) yanks focus to the first field
    whenever the editor has no currently focused field -- which is exactly the
    state left behind after a modal dialog (the Audio Search window) closes. That
    focus jump fights the user's next Tab and resets the Add dialog's scroll
    position. Pushing the fields with setFields() avoids both.
    """
    assert editor.note is not None
    names, values = [], []
    for name, value in editor.note.items():
        names.append(name)
        values.append(editor.mw.col.media.escape_media_filenames(value))
    # Anki 26.08 changed setFields(): it used to take a single list of (name, content)
    # pairs and now takes two arrays, the field names and the field contents. Handing
    # the pairs to the new API stores them as the field names -- every label in the
    # editor turns into "name,content" -- and then throws on the missing second
    # argument, so no content reaches the webview at all. The arity of setFields
    # tells the two APIs apart.
    editor.web.eval(
        f"""require("anki/ui").loaded.then(() => {{
    const names = {json.dumps(names)}, values = {json.dumps(values)};
    if (setFields.length >= 2) {{
        setFields(names, values);
    }} else {{
        setFields(names.map((name, i) => [name, values[i]]));
    }}
}});"""
    )


def init() -> None:
    """Start tracking editors as Anki creates them."""
    from aqt import gui_hooks

    gui_hooks.editor_did_init.append(track_editor)
