import contextlib
import io
import os
import tempfile
import unittest
from unittest import mock

from noctis import companion, term
from noctis.companion import BIG, LITTLE, Companion, Room, ending, look, picture
from noctis.session import Session


def entry(kind, actor="codex", task="t1", **data):
    return {"kind": kind, "actor": actor, "task_id": task, "data": data, "text": ""}


class Faces(unittest.TestCase):
    def test_every_face_fits_its_visor(self):
        self.assertEqual(set(BIG), set(LITTLE))
        for name in BIG:
            self.assertEqual([len(r) for r in BIG[name]], [10] * 6, name)
            self.assertEqual([len(r) for r in LITTLE[name]], [8] * 4, name)
            for small, wide, high in ((False, 16, 8), (True, 12, 4)):
                lines = picture(name, small)
                self.assertEqual({sum(len(t) for t, _ in l) for l in lines}, {wide}, name)
                self.assertEqual(len(lines), high, name)

    def test_every_mood_has_a_face_at_any_moment(self):
        for mood in companion.WORDS:
            for tenth in range(60):
                self.assertIn(look(mood, tenth / 10), BIG, mood)


class Moods(unittest.TestCase):
    def test_mood_follows_what_happened(self):
        for e, mood in ((entry("check", ok=False), "worried"), (entry("check", ok=True), "happy"), (entry("merge"), "wink"),
                        (entry("sent_back"), "worried"), (entry("handoff", old="gemini", new="claude"), "surprised"),
                        (entry("error"), "sad"), (entry("claim"), "focus"), (entry("result", ok=True), "scan")):
            pet = Companion()
            pet.react(e, now=100)
            self.assertEqual(pet.state({"tasks": [], "desks": []}, 101)[0], mood, e["kind"])

    def test_a_reaction_passes_and_the_state_of_the_run_shows_again(self):
        pet = Companion()
        pet.react(entry("check", ok=False), now=100)
        snap = {"tasks": [{"status": "working"}], "desks": [{"name": "codex", "state": "working"}, {"name": "claude", "state": "working"}]}
        self.assertEqual(pet.state(snap, 120), ("focus", "codex and claude are working. Side by side."))
        self.assertEqual(pet.state(snap, 300)[0], "sleep")
        self.assertEqual(pet.state(snap, 300, stopping=True)[0], "sad")

    def test_it_is_only_proud_of_a_whole_result(self):
        tasks = [{"status": "done"}, {"status": "failed"}]
        self.assertEqual(ending({"tasks": tasks}, False)[0], "worried")
        self.assertEqual(ending({"tasks": tasks[1:]}, False)[0], "sad")
        self.assertEqual(ending({"tasks": tasks[:1]}, True)[0], "stars")

    def test_names_from_a_run_cannot_move_the_cursor(self):
        pet = Companion()
        pet.react(entry("claim", actor="bad\x1b[2J"), now=100)
        self.assertNotIn("\x1b", pet.state({"tasks": [], "desks": []}, 101)[1])


class Visits(unittest.TestCase):
    def test_room_fits_and_answers(self):
        room = Room("4 agents are ready.")
        now = room.me._last
        for size in ((64, 16), (80, 24), (200, 60)):
            lines = room.draw(size, now)
            self.assertEqual(len(lines), size[1])
            self.assertLessEqual({term.width_of("".join(t for t, _ in l)) for l in lines}, {size[0]})
        x1, y1, x2, y2 = room.box
        moods = []
        for i in range(4):
            self.assertTrue(room.handle(("click", (x1 + x2) // 2, (y1 + y2) // 2), now + i))
            moods.append(room.me._mood)
        self.assertEqual(moods, ["happy", "wink", "love", "dizzy"])
        room.handle(("click", 0, y1 + 1), now + 5)
        self.assertEqual(room.me._mood, "left")
        room.handle(("text", "t"), now + 6)
        self.assertEqual(room.face(now + 7)[1], "4 agents are ready.")
        room.handle(("text", "s"), now + 14)
        self.assertEqual(room.face(now + 14.5)[1], "Ooh. A star!")
        room.face(now + 16)
        self.assertEqual(room.fed, 1)
        room.handle(("text", "z"), now + 21)
        self.assertEqual(room.face(now + 22)[0], "sleep")
        room.handle(("text", "p"), now + 23)
        self.assertEqual(room.me._mood, "surprised")
        self.assertFalse(room.handle(("key", "esc"), now + 24))

    def test_pet_off_hides_it_and_plain_output_never_has_it(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"NOCTIS_PET": "on"}):
            s = Session(None, tmp)
            with contextlib.redirect_stdout(io.StringIO()) as out:
                s.handle("/pet off")
                s.handle("/chekc")
            self.assertEqual(os.environ["NOCTIS_PET"], "off")
            self.assertIn("Did you mean /check?", out.getvalue())
            self.assertNotIn("▀", out.getvalue())
            self.assertFalse(companion.shown(s.screen))


if __name__ == "__main__":
    unittest.main()
