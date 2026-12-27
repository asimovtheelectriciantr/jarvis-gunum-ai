"""API anahtarını Windows Kimlik Bilgisi Yöneticisi'ne kaydeder / siler.

    python -m jarvis.anahtar anthropic        # kaydet (ekranda görünmez)
    python -m jarvis.anahtar anthropic --sil  # sil
"""
import argparse
import getpass
import sys

from .secrets import SERVICE


def main() -> int:
    ap = argparse.ArgumentParser(prog="python -m jarvis.anahtar")
    ap.add_argument("ad", choices=["anthropic", "openai_compat"])
    ap.add_argument("--sil", action="store_true")
    a = ap.parse_args()
    try:
        import keyring
    except ImportError:
        print("keyring kurulu değil: pip install keyring", file=sys.stderr)
        return 1
    if a.sil:
        try:
            keyring.delete_password(SERVICE, a.ad)
            print("Silindi.")
        except Exception as e:
            print(f"Silinemedi: {e}")
        return 0
    val = getpass.getpass(f"{a.ad} anahtarı (yazdıkça görünmez): ").strip()
    if not val:
        print("Boş anahtar, iptal.")
        return 1
    keyring.set_password(SERVICE, a.ad, val)
    print("Kaydedildi (Windows Kimlik Bilgisi Yöneticisi). JARVIS'i yeniden başlatın.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
