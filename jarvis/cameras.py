"""Kendi kameraların: canlı görüntü, hareket/insan algılama, bölge ve bulunma süresi
kuralları, kısa olay kaydı, saklama süresi, tekrar sınırlama, yanlış alarm işaretleme.

İlkeler:
- Algılama "insan VAR" der; KİM olduğunu söylemez. Metinlerde "kimliği doğrulanamadı".
- "Uzun süre bulunma" belirsiz bir gözlemdir, tehdit kanıtı değildir; öyle yazılır.
- Yüz tanıma ve kameralar arası kişi takibi bu sürümde YOKTUR.
- Kamera gizlilik anahtarı kapanınca tüm yakalama iş parçacıkları durur ve cihazlar
  serbest bırakılır.
"""
from __future__ import annotations

import asyncio
import collections
import threading
import time
from pathlib import Path


class CameraUnavailable(RuntimeError):
    pass


def _cv2():
    try:
        import cv2
        return cv2
    except ImportError:
        raise CameraUnavailable("opencv-python kurulu değil") from None


def parse_zone(z: str | None):
    if not z:
        return (0.0, 0.0, 1.0, 1.0)
    return tuple(float(p) for p in z.split(","))


class Detector:
    """Hareket (MOG2) + isteğe bağlı insan algılama (YOLO ONNX veya OpenCV HOG)."""

    def __init__(self, mode: str, min_area: float, yolo_path: str = ""):
        cv2 = _cv2()
        self.cv2 = cv2
        self.mode = mode
        self.min_area = min_area
        self.bg = cv2.createBackgroundSubtractorMOG2(history=300, varThreshold=32,
                                                     detectShadows=False)
        self.net = None
        self.hog = None
        if mode == "person":
            if yolo_path and Path(yolo_path).exists():
                self.net = cv2.dnn.readNetFromONNX(yolo_path)
            else:
                self.hog = cv2.HOGDescriptor()
                self.hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())

    def motion(self, frame, zone) -> float:
        cv2 = self.cv2
        h, w = frame.shape[:2]
        x1, y1, x2, y2 = int(zone[0] * w), int(zone[1] * h), int(zone[2] * w), int(zone[3] * h)
        roi = frame[y1:y2, x1:x2]
        mask = self.bg.apply(cv2.GaussianBlur(roi, (5, 5), 0))
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, cv2.getStructuringElement(
            cv2.MORPH_ELLIPSE, (5, 5)))
        return float((mask > 0).mean())

    def people(self, frame, zone) -> list[tuple[float, tuple]]:
        """[(güven, (x,y,w,h))] — yalnızca bölge içindekiler."""
        cv2 = self.cv2
        h, w = frame.shape[:2]
        out = []
        if self.net is not None:
            import numpy as np
            blob = cv2.dnn.blobFromImage(frame, 1 / 255.0, (640, 640), swapRB=True)
            self.net.setInput(blob)
            pred = self.net.forward()[0]           # YOLOv8: (84, 8400)
            pred = pred.T if pred.shape[0] < pred.shape[1] else pred
            boxes, scores = [], []
            for row in pred:
                score = float(row[4])              # sınıf 0 = insan
                if score < 0.45:
                    continue
                cx, cy, bw, bh = row[:4]
                sx, sy = w / 640, h / 640
                boxes.append([int((cx - bw / 2) * sx), int((cy - bh / 2) * sy),
                              int(bw * sx), int(bh * sy)])
                scores.append(score)
            for i in np.array(cv2.dnn.NMSBoxes(boxes, scores, 0.45, 0.5)).flatten():
                out.append((scores[int(i)], tuple(boxes[int(i)])))
        elif self.hog is not None:
            rects, weights = self.hog.detectMultiScale(frame, winStride=(8, 8), scale=1.05)
            for (x, y, bw, bh), wt in zip(rects, weights):
                out.append((float(min(1.0, wt / 2)), (int(x), int(y), int(bw), int(bh))))
        zx1, zy1, zx2, zy2 = zone
        res = []
        for conf, (x, y, bw, bh) in out:
            cx, cy = (x + bw / 2) / w, (y + bh) / h   # ayak noktası
            if zx1 <= cx <= zx2 and zy1 <= cy <= zy2:
                res.append((conf, (x, y, bw, bh)))
        return res


class RuleState:
    """Olay kuralları: bekleme süresi (cooldown) ve bölgede bulunma süresi."""

    def __init__(self, cooldown: float, dwell: float):
        self.cooldown, self.dwell = cooldown, dwell
        self.last_event: dict[str, float] = {}
        self.present_since: float | None = None
        self.absent_since: float | None = None
        self.dwell_fired = False

    def allow(self, kind: str, now: float) -> bool:
        last = self.last_event.get(kind)
        if last is not None and now - last < self.cooldown:
            return False
        self.last_event[kind] = now
        return True

    def presence(self, present: bool, now: float) -> bool:
        """Bulunma süresi eşiği aşıldığında bir kez True döner."""
        if present:
            self.absent_since = None
            if self.present_since is None:
                self.present_since = now
            if not self.dwell_fired and now - self.present_since >= self.dwell:
                self.dwell_fired = True
                return True
        else:
            if self.absent_since is None:
                self.absent_since = now
            if now - self.absent_since > 3:   # kısa kayıplarda sayaç sıfırlanmasın
                self.present_since, self.dwell_fired = None, False
        return False


class CameraWorker:
    def __init__(self, manager: "CameraManager", cam: dict, capture_factory=None):
        self.m = manager
        self.cam = cam
        self.capture_factory = capture_factory
        self.stop_ev = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True,
                                       name=f"cam-{cam['id']}")
        self.latest_jpeg: bytes | None = None
        self.status = "başlatılıyor"
        self.ok = False
        self.last_frame_ts = 0.0
        fps = manager.cfg.get("camera.fps", 5)
        pre = manager.cfg.get("camera.clip_pre_seconds", 3)
        self.buffer: collections.deque = collections.deque(maxlen=max(1, int(fps * pre)))
        self.recording: dict | None = None

    def _source(self):
        src = self.cam["source"]
        if src.isdigit():
            return int(src)
        user = self.cam.get("username")
        pw = self.m.app.entities.get_secret("cameras", self.cam["id"], "password")
        if user and "://" in src:
            scheme, rest = src.split("://", 1)
            from urllib.parse import quote
            cred = quote(user, safe="") + (":" + quote(pw, safe="") if pw else "")
            return f"{scheme}://{cred}@{rest}"
        return src

    def _open(self):
        if self.capture_factory:
            return self.capture_factory(self.cam)
        cv2 = _cv2()
        cap = cv2.VideoCapture(self._source())
        if not cap.isOpened():
            raise CameraUnavailable("açılamadı (adres/kullanıcı/parola veya kablo?)")
        return cap

    def _run(self) -> None:
        cfg = self.m.cfg
        while not self.stop_ev.is_set():
            cap = None
            try:
                cap = self._open()
                cv2 = _cv2()
                det = Detector(self.cam.get("detect", "motion"), cfg.get("camera.min_area", .01),
                               cfg.get("camera.yolo_onnx", ""))
                rules = RuleState(cfg.get("camera.cooldown_seconds", 60),
                                  cfg.get("camera.dwell_seconds", 20))
                zone = parse_zone(self.cam.get("zone"))
                period = 1.0 / max(1, cfg.get("camera.fps", 5))
                warm = 0
                fails = 0
                while not self.stop_ev.is_set():
                    t0 = time.time()
                    ok, frame = cap.read()
                    if not ok or frame is None:
                        fails += 1
                        if fails > 20:
                            raise CameraUnavailable("görüntü alınamıyor")
                        time.sleep(0.2)
                        continue
                    fails = 0
                    h, w = frame.shape[:2]
                    if w > 640:
                        frame = cv2.resize(frame, (640, int(h * 640 / w)))
                    self.ok, self.status, self.last_frame_ts = True, "canlı", time.time()
                    self.buffer.append(frame)
                    self._process(det, rules, zone, frame, warm)
                    warm += 1
                    ok2, jpg = cv2.imencode(".jpg", self._overlay(frame, zone),
                                            [cv2.IMWRITE_JPEG_QUALITY, 70])
                    if ok2:
                        self.latest_jpeg = jpg.tobytes()
                    self._feed_recording(frame)
                    time.sleep(max(0.0, period - (time.time() - t0)))
            except CameraUnavailable as e:
                self.ok, self.status = False, str(e)
            except Exception as e:
                self.ok, self.status = False, f"hata: {type(e).__name__}: {e}"
            finally:
                if cap is not None:
                    try:
                        cap.release()
                    except Exception:
                        pass
                self._finish_recording()
            self.stop_ev.wait(5)

    def _overlay(self, frame, zone):
        cv2 = _cv2()
        img = frame.copy()
        h, w = img.shape[:2]
        if zone != (0.0, 0.0, 1.0, 1.0):
            cv2.rectangle(img, (int(zone[0] * w), int(zone[1] * h)),
                          (int(zone[2] * w), int(zone[3] * h)), (255, 200, 80), 1)
        cv2.putText(img, time.strftime("%H:%M:%S"), (8, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                    (255, 255, 255), 1)
        return img

    def _process(self, det: Detector, rules: RuleState, zone, frame, warm: int) -> None:
        if warm < 15:          # arka plan modeli otursun
            det.motion(frame, zone)
            return
        now = time.time()
        moving = det.motion(frame, zone) >= det.min_area
        if det.mode == "motion":
            if moving and rules.allow("motion", now):
                self.m.emit(self, "motion", "hareket algılandı", None)
            return
        people = det.people(frame, zone) if (moving or rules.present_since) else []
        present = bool(people)
        if present and rules.allow("person", now):
            conf = max(c for c, _ in people)
            self.m.emit(self, "person", "insan algılandı — kimliği doğrulanamadı", conf)
        if rules.presence(present, now):
            self.m.emit(self, "dwell", f"bölgede {int(rules.dwell)} sn'den uzun süre insan "
                        "görüldü — belirsiz gözlem, tehdit kanıtı değildir", None)

    # --- kısa kayıt
    def start_recording(self, path: Path) -> None:
        if self.recording:
            return
        cv2 = _cv2()
        if not self.buffer:
            return
        h, w = self.buffer[-1].shape[:2]
        fourcc = (cv2.VideoWriter_fourcc(*"mp4v") if hasattr(cv2, "VideoWriter_fourcc")
                  else cv2.VideoWriter.fourcc(*"mp4v"))
        wr = cv2.VideoWriter(str(path), fourcc, float(self.m.cfg.get("camera.fps", 5)), (w, h))
        for f in self.buffer:
            wr.write(f)
        self.recording = {"writer": wr, "until": time.time() + self.m.cfg.get(
            "camera.clip_post_seconds", 5), "size": (w, h)}

    def _feed_recording(self, frame) -> None:
        r = self.recording
        if not r:
            return
        if frame.shape[1::-1] == r["size"]:
            r["writer"].write(frame)
        if time.time() > r["until"]:
            self._finish_recording()

    def _finish_recording(self) -> None:
        if self.recording:
            self.recording["writer"].release()
            self.recording = None

    def start(self):
        self.thread.start()

    def stop(self):
        self.stop_ev.set()


class CameraManager:
    def __init__(self, app, capture_factory=None):
        self.app = app
        self.capture_factory = capture_factory
        self.workers: dict[int, CameraWorker] = {}
        self.clips = app.cfg.data_dir / "kamera_kayitlari"
        self.clips.mkdir(parents=True, exist_ok=True)
        self._loop: asyncio.AbstractEventLoop | None = None

    @property
    def cfg(self):
        return self.app.cfg

    def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self.reload()

    def reload(self) -> None:
        self.stop_all()
        if not self.app.privacy()["camera"]:
            return
        for cam in self.app.entities.list("cameras"):
            if cam.get("enabled", True):
                w = CameraWorker(self, cam, self.capture_factory)
                self.workers[cam["id"]] = w
                w.start()

    def stop_all(self) -> None:
        for w in self.workers.values():
            w.stop()
        for w in self.workers.values():
            w.thread.join(timeout=3)
            w._finish_recording()
        self.workers.clear()

    def emit(self, worker: CameraWorker, kind: str, text: str, conf: float | None) -> None:
        """Kamera iş parçacığından çağrılır."""
        ts = time.time()
        stem = f"{worker.cam['id']}_{time.strftime('%Y%m%d_%H%M%S')}_{kind}"
        snap = self.clips / f"{stem}.jpg"
        clip = self.clips / f"{stem}.mp4"
        try:
            if worker.latest_jpeg:
                snap.write_bytes(worker.latest_jpeg)
            worker.start_recording(clip)
        except Exception:
            pass
        eid = self.app.storage.execute(
            "INSERT INTO camera_events(ts,camera_id,camera,kind,text,confidence,clip,snapshot) "
            "VALUES (?,?,?,?,?,?,?,?)", (ts, worker.cam["id"], worker.cam["name"], kind, text,
                                         conf, clip.name, snap.name if snap.exists() else None))
        data = {"id": eid, "camera": worker.cam["name"], "camera_id": worker.cam["id"],
                "kind": kind, "text": f"{worker.cam['name']}: {text}",
                "confidence": conf, "snapshot": snap.name if snap.exists() else None}
        self.app.bus.publish("camera_event", data, source="camera", kind="inferred", feed=True)
        if self._loop and kind in ("person", "dwell"):
            asyncio.run_coroutine_threadsafe(
                self.app.notify_camera(dict(worker.cam), kind, text), self._loop)

    def mark_false_alarm(self, event_id: int, value: bool = True) -> dict:
        self.app.storage.execute("UPDATE camera_events SET false_alarm=? WHERE id=?",
                                 (int(value), event_id))
        r = self.app.storage.query("SELECT camera_id FROM camera_events WHERE id=?",
                                   (event_id,))
        stats = {}
        if r:
            cid = r[0]["camera_id"]
            s = self.app.storage.query(
                "SELECT COUNT(*) n, SUM(false_alarm) f FROM camera_events WHERE camera_id=? "
                "AND ts>?", (cid, time.time() - 7 * 86400))[0]
            stats = {"events_7d": s["n"], "false_7d": s["f"] or 0}
            if s["n"] >= 5 and (s["f"] or 0) / s["n"] > 0.5:
                stats["advice"] = ("Bu kamerada yanlış alarm oranı yüksek: bölgeyi daraltın, "
                                   "algılamayı 'person' yapın veya min_area değerini artırın.")
        return stats

    def events(self, limit: int = 50) -> list[dict]:
        return self.app.storage.query(
            "SELECT * FROM camera_events ORDER BY id DESC LIMIT ?", (limit,))

    def cleanup(self) -> int:
        days = self.cfg.get("camera.retention_days", 7)
        cutoff = time.time() - days * 86400
        n = 0
        for p in self.clips.glob("*"):
            if p.stat().st_mtime < cutoff:
                p.unlink(missing_ok=True)
                n += 1
        self.app.storage.execute("DELETE FROM camera_events WHERE ts < ?", (cutoff,))
        return n

    async def loop(self) -> None:
        while True:
            try:
                self.cleanup()
            except Exception:
                pass
            await asyncio.sleep(3600)

    def file_path(self, name: str) -> Path | None:
        import re
        if not re.fullmatch(r"[0-9]+_[0-9_]+_[a-z]+\.(jpg|mp4)", name):
            return None
        p = self.clips / name
        return p if p.exists() else None

    def status(self) -> dict:
        cams = self.app.entities.list("cameras")
        if not self.app.privacy()["camera"]:
            return {"state": "disabled", "detail": "kamera gizlilik anahtarı kapalı"}
        if not cams:
            return {"state": "warn", "detail": "kamera eklenmedi (Kurulum > Kameralar)"}
        live = sum(1 for w in self.workers.values() if w.ok)
        return {"state": "ok" if live == len(self.workers) and live else "error",
                "detail": f"{live}/{len(self.workers)} canlı",
                "cameras": [{"id": i, "name": w.cam["name"], "ok": w.ok, "status": w.status}
                            for i, w in self.workers.items()]}
