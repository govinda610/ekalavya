"""The Ekalavya story cutscene (/story) and the tutor's [[show:…]] screen pointers."""

from fastapi.testclient import TestClient

from eklavya import webapp
from eklavya.commands import strip_show_me
from eklavya.middleware import _OPEN_PATHS
from eklavya.prompts import TEACHING_PRINCIPLES


def test_story_page_tells_the_whole_story_and_reuses_the_sign_in_scene():
    html = TestClient(webapp.create_app()).get("/story").text
    for beat in ("The hall was closed to him", "teacher of clay", "finest archer",
                 "took the thumb that drew it", "clay teacher talks back", "Keep your thumb", "Enter the forest"):
        assert beat in html
    assert html.count('class="panel') == 6
    assert "lone forest archer" in html          # the sign-in page's animated forest scene
    assert "story-done" in html                  # tells the app when it ends


def test_story_is_public_so_visitors_can_read_it_before_signing_up():
    assert "/story" in _OPEN_PATHS


def test_the_app_plays_the_story_once_and_offers_a_replay():
    assert "ek_story_seen" in webapp._INDEX and "playStory()" in webapp._INDEX
    assert "The story of Ekalavya" in webapp._INDEX


def test_the_tutor_is_told_how_to_point_at_the_screen():
    assert "[[show:NAME]]" in TEACHING_PRINCIPLES and "editor, run, submit" in TEACHING_PRINCIPLES
    for name in ("editor", "run", "submit", "library", "help"):
        assert f"{name}:[" in webapp._INDEX           # every name in the prompt has a target


def test_the_terminal_drops_web_only_pointers():
    assert strip_show_me("Open the editor [[show:editor]] and press Run [[show:run]].") == \
        "Open the editor and press Run."
