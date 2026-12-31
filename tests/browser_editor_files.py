"""Check the files from the real editor against the public command-line download."""

import json
import zipfile

from playwright.sync_api import expect


def open_files(page):
    trigger = page.locator('[data-command="files"]')
    if not trigger.is_visible() and page.locator("#editor-compact-tools").is_visible():
        page.locator("#editor-compact-tools").press("Enter")
    trigger.press("Enter")
    dialog = page.locator("#editor-files")
    expect(dialog).to_be_visible()
    return dialog


def pack(page, dialog):
    with page.expect_download() as download:
        dialog.locator("[data-archive]").click()
    return download.value


def choose(dialog, name, data):
    dialog.locator("#solution-file").set_input_files(
        {"name": name, "mimeType": "text/plain", "buffer": data}
    )


def check_files(browser, base, artifacts):
    errors = []
    with browser.new_page(locale="zh-CN", viewport={"width": 1366, "height": 768}) as page:
        page.on("pageerror", lambda exc: errors.append(type(exc).__name__))
        url = base + "/problems/sum-positive/"
        page.goto(url)
        control = page.locator(".cm-content")
        expect(control).to_be_visible()
        control.press("ControlOrMeta+a")
        before = "def solve(values): return sum(values)\n"
        page.keyboard.insert_text(before)
        source = page.locator("#source")
        expect(source).to_have_value(before)
        text = "# 学习 🧮 <i>text</i>\ndef solve(values):\n    return 7\n"
        file = ("\ufeff" + text.replace("\n", "\r\n")).encode()
        requests = []
        page.on("request", lambda req: requests.append(req))
        dialog = open_files(page)
        preview = dialog.locator("[data-preview] pre")
        choose(dialog, "notes.py", file)
        expect(preview).to_have_text(text)
        expect(preview.locator("i")).to_have_count(0)
        expect(source).to_have_value(before)
        dialog.screenshot(path=artifacts / "files-zh.png")
        page.keyboard.press("Escape")
        expect(dialog).to_be_hidden()
        expect(source).to_have_value(before)
        open_files(page)
        expect(preview).to_be_hidden()
        for name, body, message in [
            ("solution.js", b"// js", ".py"),
            ("image.py", b"\xff", "UTF-8"),
            ("nul.py", b"1\x002", "UTF-8"),
            ("long.py", "🧮".encode() * 20000 + b"x", "20,000"),
            ("large.py", b"x" * 80004, "太大"),
        ]:
            choose(dialog, name, body)
            expect(dialog.locator("[data-import-status]")).to_contain_text(message)
            expect(preview).to_be_hidden()
            expect(source).to_have_value(before)

        page.evaluate("""() => {
            const read = File.prototype.arrayBuffer;
            File.prototype.arrayBuffer = function() {
                if (this.name !== 'late.py') return read.call(this);
                return new Promise(resolve => {
                    window.resumeFile = () => resolve(read.call(this));
                });
            };
        }""")
        choose(dialog, "late.py", b"# late")
        choose(dialog, "new.py", file)
        expect(preview).to_have_text(text)
        page.evaluate("() => window.resumeFile()")
        dialog.locator("[data-replace]").press("Enter")
        expect(source).to_have_value(text)
        control.press("ControlOrMeta+z")
        expect(source).to_have_value(before)
        control.press("ControlOrMeta+Shift+KeyZ")
        expect(source).to_have_value(text)
        open_files(page)
        with page.expect_download() as result:
            dialog.locator("[data-code]").click()
        assert result.value.path().read_bytes() == text.encode()
        exercise = base + "/api/v1/problems/sum-positive/"
        assert not any(r.method != "GET" or r.url == exercise for r in requests)

        def changed(route):
            response = route.fetch()
            data = response.json()
            data["source_digest"] = "0" * 64
            route.fulfill(response=response, json=data)

        page.route(exercise, changed)
        downloads = []
        page.on("download", lambda item: downloads.append(item))
        dialog.locator("[data-archive]").click()
        expect(dialog.locator("[data-download-status]")).to_contain_text("无法取得")
        expect(source).to_have_value(text)
        assert not downloads
        page.unroute(exercise, changed)
        with zipfile.ZipFile(pack(page, dialog).path()) as archive:
            name = next(key for key in archive.namelist() if key.endswith("/solution.py"))
            assert archive.read(name) == text.encode()
        assert len(downloads) == 1
        metadata = [r for r in requests if r.url == exercise]
        assert len(metadata) == 2
        for req in metadata:
            assert req.method == "GET" and req.post_data is None
            assert "cookie" not in req.all_headers() and "referer" not in req.all_headers()
        assert not any(r.method != "GET" for r in requests)
        assert not errors

    with browser.new_page(locale="en-US", viewport={"width": 320, "height": 740}) as phone:
        phone.on("pageerror", lambda exc: errors.append(type(exc).__name__))
        phone.goto(base + "/problems/cuda-vector-add/")
        expect(phone.locator(".cm-content")).to_be_attached()
        dialog = open_files(phone)
        expect(dialog.locator("h2")).to_have_text("Local files")
        assert dialog.evaluate("el => el.scrollWidth <= el.clientWidth")
        body = b"//" + "界".encode() * 6666
        choose(dialog, "kernel.cu", body + b"x")
        expect(dialog.locator("[data-import-status]")).to_contain_text("UTF-8 bytes")
        choose(dialog, "kernel.cu", body)
        expect(dialog.locator("[data-preview]")).to_be_visible()
        assert dialog.evaluate("el => el.scrollWidth <= el.clientWidth")
        expect(dialog.locator("[data-replace]")).to_be_in_viewport(ratio=1)
        assert dialog.locator("[data-extension]").evaluate(
            "el => el.clientHeight <= parseFloat(getComputedStyle(el).lineHeight) + 1"
        )
        dialog.screenshot(path=artifacts / "files-en-320.png")
        dialog.locator("[data-replace]").click()
        expect(phone.locator("#source")).to_have_value(body.decode())
        with zipfile.ZipFile(pack(phone, open_files(phone)).path()) as archive:
            name = next(key for key in archive.namelist() if key.endswith("/solution.cu"))
            assert archive.read(name) == body
        assert not errors


def export_directory(page, base, slug, directory, solution):
    """Only write the two expected entries to a new directory owned by this check."""
    tab = page.context.new_page()
    try:
        tab.goto(f"{base}/problems/{slug}/")
        expect(tab.locator(".cm-content")).to_be_visible()
        dialog = open_files(tab)
        original = tab.locator("#source").input_value()
        dialog.locator("#solution-file").set_input_files(directory / solution)
        expect(dialog.locator("[data-preview]")).to_be_visible()
        expect(tab.locator("#source")).to_have_value(original)
        dialog.locator("[data-replace]").press("Enter")
        expect(tab.locator("#source")).to_have_value((directory / solution).read_text())
        saved = pack(tab, open_files(tab))
        expected = json.loads((directory / "exercise.json").read_bytes())
        root = f"{slug}-v{expected['package']['problem']['revision']}"
        dest = directory.parent / root
        dest.mkdir(mode=0o700)
        assert saved.suggested_filename == root + ".zip"
        with zipfile.ZipFile(saved.path()) as archive:
            filenames = [f"{root}/exercise.json", f"{root}/{solution}"]
            assert sorted(archive.namelist()) == filenames
            for name in filenames:
                info = archive.getinfo(name)
                assert info.file_size <= 512000 and info.external_attr >> 16 == 0o100600
            metadata, code = (archive.read(name) for name in filenames)
        assert json.loads(metadata) == expected
        assert code == (directory / solution).read_bytes()
        (dest / solution).write_bytes(code)
        (dest / "exercise.json").write_bytes(metadata)
        return dest
    finally:
        tab.close()
