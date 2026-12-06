#!/usr/bin/env python3
"""t622u (Dec 5 7:50 PM ET): /og/story/<id>.jpg answered HTTP 500 {"error": "handle_get() takes 1 positional argument but 2 were given"} because
story_image.handle_get(path) did not take the qs argument server.py passes to every add-on. x7 could not prove the page served its card and a rank 7+ post
was blocked. Every routed add-on must accept (path, qs)."""
import importlib, inspect, os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import addons
import story_image as SI


class Route(unittest.TestCase):
    def test_story_image_takes_path_and_qs(self):
        self.assertEqual(SI.handle_get("/og/story/h-136cb9cabe8b55.jpg", {"v": ["abc"]})[0], 404)       # nothing stored: a clean 404, not a TypeError
        self.assertEqual(SI.handle_get("/og/story/h-136cb9cabe8b55.jpg")[0], 404)
        self.assertEqual(SI.handle_get("/og/story/bad.jpg", {})[0], 404)

    def test_server_call_shape_for_the_og_routes(self):
        for pre, name in addons.ROUTES.items():
            if not pre.startswith("/og"): continue
            m = importlib.import_module(name)
            sig = inspect.signature(m.handle_get)
            try: sig.bind(pre + "/x", {})
            except TypeError as ex: self.fail(f"{name}.handle_get cannot be called like server.py calls it: {ex}")

    def test_stored_image_is_served_with_qs(self):
        import tempfile, shutil
        d = tempfile.mkdtemp()
        try:
            open(os.path.join(d, "h-136cb9cabe8b55.jpg"), "wb").write(b"\xff\xd8\xff" + b"0" * 100)
            from unittest import mock
            with mock.patch.object(SI, "jpeg_path", return_value=os.path.join(d, "h-136cb9cabe8b55.jpg")):
                r = SI.handle_get("/og/story/h-136cb9cabe8b55.jpg", {"v": ["cddf703246"]})
            self.assertEqual(r[0], 200); self.assertEqual(r[2], "image/jpeg")
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
