"""JARVIS'i başlatır: yerel sunucu + masaüstü penceresi.

    python -m jarvis              # masaüstü penceresi (pywebview / WebView2)
    python -m jarvis --browser    # varsayılan tarayıcıda aç
    python -m jarvis --headless   # yalnızca sunucu
"""
from __future__ import annotations

import argparse
import logging
import socket
import sys
import threading
import time
import webbrowser


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="jarvis")
    ap.add_argument("--browser", action="store_true", help="tarayıcıda aç")
    ap.add_argument("--headless", action="store_true", help="pencere açma")
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--simulation", action="store_true", help="SİMÜLASYON modeli ve olayları")
    ap.add_argument("--web-port", type=int, help="Yalnızca mobil arayüz için yerel tünel portu")
    ap.add_argument("--test-profile", action="store_true", help="Boş ve geçici çevrimdışı profil")
    ap.add_argument("--self-test", action="store_true", help="Geçici profilde pencere açılış testi")
    ap.add_argument("--verify-offline", action="store_true", help="Çevrimdışı kabul denetimi")
    args = ap.parse_args(argv)
    if args.verify_offline:
        from .verify import main as verify
        return verify()
    if args.self_test:
        args.test_profile = True
        args.port = free_port()

    from .config import ConfigError, load_config
    from .secrets import setup_logging
    try:
        if args.test_profile:
            import tempfile
            from pathlib import Path
            from .config import Config
            temporary = tempfile.TemporaryDirectory(prefix="jarvis-test-")
            root = Path(temporary.name)
            cfg = Config(source=root / "test.toml")
            cfg.set("paths.data_dir", str(root))
            cfg.set("llm.order", [])
            cfg.set("voice.speak_replies", False)
            cfg.set("gods_eye.tile_url", "")
            cfg.set("test.isolated", True)
        else:
            cfg = load_config()
    except ConfigError as e:
        print(f"AYAR HATASI: {e}", file=sys.stderr)
        return 2
    setup_logging(cfg.data_dir / "kayitlar")
    if args.simulation:
        cfg.set("simulation.enabled", True)
        cfg.set("llm.order", ["simulation"])

    import uvicorn
    from .app import App
    from .server import create_app

    core = App(cfg)
    if sys.platform == "win32" and not args.test_profile and not args.headless:
        import ctypes

        def popup(events):
            first = events[0]
            detail = first["detail"]
            if len(events) > 1:
                detail += f"\n+ {len(events)-1} bildirim · Günüm panelinde"
            threading.Thread(target=ctypes.windll.user32.MessageBoxW,
                             args=(0, detail, "JARVIS · " + first["label"], 0x40040),
                             daemon=True).start()
        core.agenda.desktop = popup
    web = create_app(core)
    port = args.port or cfg.get("server.port") or 8765
    # Port gerçekten dinleniyor mu? (bind denemesi TIME_WAIT yüzünden yanıltıcı olur)
    with socket.socket() as s:
        s.settimeout(0.5)
        if s.connect_ex(("127.0.0.1", port)) == 0:
            print(f"UYARI: {port} portu dolu (JARVIS zaten açık olabilir), boş port seçiliyor.")
            port = free_port()
    host = cfg.get("server.host", "127.0.0.1")
    server = uvicorn.Server(uvicorn.Config(web, host=host, port=port, log_level="warning",
                                           proxy_headers=False, access_log=False))
    gateway = None
    if args.web_port is not None:
        if (not cfg.get("phone.enabled") or not cfg.get("phone.public_host")
                or not 1024 <= args.web_port <= 65535 or args.web_port == port):
            print("Web başlatılamadı. Kurulum'dan telefon ve alan adını ayarlayın, ayrı port seçin.")
            core.storage.close()
            return 2
        gateway = uvicorn.Server(uvicorn.Config(web.state.mobile, host="127.0.0.1",
                                 port=args.web_port, access_log=False, proxy_headers=False,
                                 lifespan="off", log_level="warning", limit_concurrency=30))

    def run_servers():
        if not gateway:
            server.run()
            return
        import asyncio

        async def run():
            async def paired(srv):
                try:
                    await srv.serve()
                finally:
                    server.should_exit = gateway.should_exit = True
            await asyncio.gather(paired(server), paired(gateway))
        asyncio.run(run())
    url = f"http://127.0.0.1:{port}/"

    if args.headless:
        print(f"JARVIS çalışıyor: {url}  (oturum anahtarı sayfaya gömülüdür)")
        run_servers()
        return 0

    th = threading.Thread(target=run_servers, daemon=True)
    th.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)

    if not server.started:
        print("Yerel sunucu başlatılamadı.")
        return 3
    if not args.browser:
        try:
            import webview  # pywebview
            window = webview.create_window("JARVIS", url, width=1500, height=920,
                                           min_size=(1100, 700), hidden=args.self_test,
                                           background_color="#05080d")
            if args.self_test:
                checks = []

                def verify_window():
                    try:
                        for _ in range(60):
                            if window.evaluate_js(
                                "document.querySelectorAll('#newsSources input').length === 10"
                                " && !!document.getElementById('planSave')"
                                " && !!document.getElementById('btnPtt')"):
                                checks.append(True)
                                break
                            time.sleep(0.2)
                    finally:
                        window.destroy()
                webview.start(verify_window, private_mode=True, storage_path=str(root / "webview"))
                print("JARVIS UI OK" if checks else "JARVIS UI FAIL")
            else:
                webview.start(private_mode=True)
            server.should_exit = True
            th.join(timeout=5)
            return 4 if args.self_test and not checks else 0
        except ImportError:
            if args.self_test:
                return 5
            logging.getLogger("jarvis").warning("pywebview yok; tarayıcı açılıyor")
    webbrowser.open(url)
    print(f"JARVIS: {url}  — kapatmak için Ctrl+C")
    try:
        while th.is_alive():
            time.sleep(0.5)
    except KeyboardInterrupt:
        server.should_exit = True
        th.join(timeout=5)
    return 0


if __name__ == "__main__":
    sys.exit(main())
