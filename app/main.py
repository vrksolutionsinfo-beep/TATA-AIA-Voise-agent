import argparse
import queue
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk, filedialog
import wave
import psutil

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = "app"

from .config import CFG, ROOT
from .dialogue import Session, INTRO
from .storage import Repository


class Desktop:
    def __init__(self, root, repo):
        self.root, self.repo = root, repo
        root.title("Devi · Telugu recruitment studio")
        root.geometry("920x660")
        self.events = queue.Queue()
        self.task = self.voice = self.session = None
        self.session_id = 0
        self.status = tk.StringVar(value="Ready")
        self.performance = tk.StringVar()
        self.mode = tk.StringVar(value="Text")
        self.model = tk.StringVar(value=CFG["stt"])
        self.speed = tk.DoubleVar(value=CFG["speed"])
        self.mic = tk.StringVar(value="Default")
        self.output = tk.StringVar(value="Default")
        controls = ttk.Frame(root, padding=8)
        controls.pack(fill="x")
        ttk.Combobox(
            controls,
            textvariable=self.mode,
            values=["Text", "Voice"],
            state="readonly",
            width=7,
        ).pack(side="left")
        for title, fn in (
            ("Start", self.start),
            ("Pause / resume", self.pause),
            ("End", self.end),
            ("Reset", self.reset),
        ):
            ttk.Button(controls, text=title, command=fn).pack(side="left")
        ttk.Label(controls, textvariable=self.status).pack(side="right")
        tabs = ttk.Notebook(root)
        tabs.pack(fill="both", expand=True)
        live = ttk.Frame(tabs, padding=8)
        setup = ttk.Frame(tabs, padding=12)
        tabs.add(live, text="Conversation")
        tabs.add(setup, text="Audio & preview")
        self.log = tk.Text(
            live, wrap="word", height=14, state="disabled", font=("Nirmala UI", 12)
        )
        self.log.pack(fill="both", expand=True)
        self.details = tk.StringVar()
        ttk.Label(live, textvariable=self.details, wraplength=840).pack(anchor="w")
        self.entry = ttk.Entry(live, font=("Nirmala UI", 12))
        self.entry.pack(fill="x")
        self.entry.bind("<Return>", lambda _: self.send())
        ttk.Button(live, text="Send text", command=self.send).pack(anchor="e")
        self.devices = {}
        try:
            import sounddevice as sd  # pyrefly: ignore[missing-import]

            self.devices = {
                f"{i} · {d['name']}": (i, d) for i, d in enumerate(sd.query_devices())
            }
        except (ImportError, OSError, RuntimeError):
            pass
        for title, var, values in [
            (
                "Microphone",
                self.mic,
                ["Default"]
                + [s for s, (_, d) in self.devices.items() if d["max_input_channels"]],
            ),
            (
                "Speaker",
                self.output,
                ["Default"]
                + [s for s, (_, d) in self.devices.items() if d["max_output_channels"]],
            ),
            (
                "Local speech recognition",
                self.model,
                ["vosk", "base", "tiny", "telugu-small"],
            ),
        ]:
            ttk.Label(setup, text=title).pack(anchor="w")
            ttk.Combobox(
                setup, textvariable=var, values=values, state="readonly", width=55
            ).pack(anchor="w")
        ttk.Label(setup, text="Indic Tiny Telugu · Female · Speaking speed").pack(
            anchor="w"
        )
        ttk.Spinbox(
            setup,
            from_=0.8,
            to=1.2,
            increment=0.05,
            format="%.2f",
            textvariable=self.speed,
            state="readonly",
            width=8,
        ).pack(anchor="w")
        for label, key, low, high, step in (
            ("Silence timeout (seconds)", "silence_seconds", 2, 30, 1),
            ("End of turn (milliseconds)", "end_silence_ms", 300, 2000, 50),
            ("Speech detection threshold", "vad_threshold", 0.2, 0.9, 0.05),
        ):
            row = ttk.Frame(setup)
            row.pack(anchor="w")
            ttk.Label(row, text=label, width=32).pack(side="left")
            value = tk.DoubleVar(value=CFG[key])

            def adjust(*args, setting=key, variable=value, minimum=low, maximum=high):
                try:
                    number = variable.get()
                except tk.TclError:
                    return
                if minimum <= number <= maximum:
                    CFG[setting] = number

            value.trace_add("write", adjust)
            ttk.Spinbox(
                row, textvariable=value, from_=low, to=high, increment=step, width=6
            ).pack(side="left")
        ttk.Button(
            setup, text="Select recruitment FAQ file", command=self.select_faq
        ).pack(anchor="w")
        self.preview_text = ttk.Entry(setup, width=65)
        self.preview_text.insert(0, "నమస్కారమండి! నా పేరు " + CFG["telugu_name"] + ".")
        self.preview_text.pack(anchor="w")
        ttk.Button(setup, text="Preview sentence", command=self.preview).pack(
            anchor="w"
        )
        self.sample = tk.StringVar(value="greeting.wav")
        ttk.Combobox(
            setup,
            textvariable=self.sample,
            values=sorted(
                p.name for p in (ROOT / "artifacts/voice_samples").glob("*.wav")
            ),
            state="readonly",
            width=50,
        ).pack(anchor="w")
        ttk.Button(
            setup, text="Play selected WAV", command=lambda: self.preview(True)
        ).pack(anchor="w")
        ttk.Label(root, textvariable=self.performance).pack(anchor="w")
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.paused = False
        self.cancel = threading.Event()
        self.tick()

    def append(self, line):
        self.log.configure(state="normal")
        self.log.insert("end", line + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def device(self, var):
        return self.devices.get(var.get(), (None, None))[0]

    def launch(self, fn):
        generation = self.session_id

        def run():
            try:
                fn()
            except Exception as exc:
                self.events.put((generation, "Error · " + str(exc)))
            finally:
                self.events.put((generation, None))

        self.task = threading.Thread(target=run, daemon=True)
        self.task.start()

    def start(self):
        if (
            self.task
            and self.task.is_alive()
            or self.session
            and self.session.state != "ended"
        ):
            return
        self.reset()
        self.session = Session(self.repo)
        self.started = time.monotonic()
        if self.mode.get() == "Text":
            self.append(INTRO)
            self.status.set("Text session")
            return
        from .audio import VoiceSession, Headset

        sid = self.session_id
        try:
            self.voice = VoiceSession(
                self.session,
                Headset(self.device(self.mic), self.device(self.output)),
                lambda line: self.events.put((sid, line)),
                self.model.get(),
                self.speed.get(),
            )
        except Exception as exc:
            self.append(str(exc))
            self.end()
            return
        self.launch(self.voice.run)

    def select_faq(self):
        if self.session and self.session.state != "ended":
            return
        path = filedialog.askopenfilename(filetypes=[("Recruitment FAQ", "*.json")])
        if path:
            from .dialogue import Knowledge

            previous = CFG["knowledge_path"]
            CFG["knowledge_path"] = path
            if not Knowledge().entries:
                CFG["knowledge_path"] = previous
                self.status.set("No usable candidate-facing entries")
            else:
                self.status.set("FAQ file loaded")

    def preview(self, sample=False):
        if (
            self.task
            and self.task.is_alive()
            or self.session
            and self.session.state != "ended"
        ):
            return
        sentence, speed, path, device = (
            self.preview_text.get(),
            self.speed.get(),
            ROOT / "artifacts/voice_samples" / self.sample.get(),
            self.device(self.output),
        )
        self.cancel.clear()

        def run():
            import numpy as np
            from .audio import Headset
            from .speech import FemaleVoice

            if sample:
                with wave.open(str(path), "rb") as w:
                    rate = w.getframerate()
                    audio = (
                        np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(
                            "float32"
                        )
                        / 32768
                    )
            else:
                engine = FemaleVoice()
                audio, rate = engine.render(sentence, speed), engine.rate
            Headset(speaker=device).play(audio, rate, lambda: not self.cancel.is_set())

        self.launch(run)

    def send(self):
        if (
            not self.session
            or self.voice
            or self.paused
            or self.session.state == "ended"
        ):
            return
        text = self.entry.get()
        self.entry.delete(0, "end")
        self.append("› " + text)
        self.append(self.session.turn(text))
        self.status.set(self.session.state)
        self.details.set(
            f"{self.session.intent} · {self.session.source} · {self.session.reason} · Consent {self.session.consent} · "
            + ", ".join(self.session.fields.values())
        )

    def pause(self):
        if not self.session:
            return
        self.paused = not self.paused
        if self.voice:
            self.voice.invalidate()
            if self.paused:
                self.voice.paused.set()
            else:
                self.voice.paused.clear()
        self.status.set("Paused" if self.paused else "Active")

    def end(self):
        self.cancel.set()
        if self.voice:
            self.voice.stop.set()
        if self.session and not self.voice:
            self.session.end("incomplete")
        self.status.set("Stopped")

    def reset(self):
        self.end()
        if self.task and self.task.is_alive():
            return
        self.session_id += 1
        self.session = self.voice = None
        self.paused = False
        self.details.set("")
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self.status.set("Ready")

    def tick(self):
        while not self.events.empty():
            sid, message = self.events.get_nowait()
            if sid != self.session_id:
                continue
            if message is None:
                if self.voice and self.session and self.session.state != "ended":
                    self.session.end("incomplete")
                self.voice = None
                self.status.set("Stopped")
            else:
                self.append(message)
                if self.voice and self.session:
                    self.status.set(message.split(" · ")[0][:36])
                    self.details.set(
                        f"{self.session.state} · {self.session.intent} · {self.session.source} · Consent {self.session.consent} · "
                        + ", ".join(self.session.fields.copy().values())
                    )
        if (
            self.session
            and self.session.state != "ended"
            and time.monotonic() - self.started > CFG["session_seconds"]
        ):
            self.end()
        self.performance.set(
            f"CPU {psutil.cpu_percent():.0f}% · Process {psutil.Process().memory_info().rss / 1e6:.0f} MB · Available {psutil.virtual_memory().available / 1e9:.1f} GB"
        )
        self.root.after(250, self.tick)

    def close(self):
        self.end()
        if self.task and self.task.is_alive():
            self.root.after(100, self.close)
        else:
            self.root.destroy()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--text", action="store_true")
    parser.add_argument("--export")
    parser.add_argument("--delete")
    args = parser.parse_args()
    repo = Repository()
    if args.export:
        repo.export(args.export)
    elif args.delete:
        repo.delete(args.delete)
    elif args.text:
        session = Session(repo)
        print(INTRO)
        while session.state != "ended":
            try:
                text = input("> ")
            except EOFError:
                break
            print(session.turn(text))
    else:
        root = tk.Tk()
        Desktop(root, repo)
        root.mainloop()


if __name__ == "__main__":
    main()
