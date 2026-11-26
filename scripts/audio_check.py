"""Local headset loopback test. No file is created."""

import numpy as np
import sounddevice as sd


def main():
    print(sd.query_devices())
    mic = input("Microphone device number (Enter for default): ").strip()
    out = input("Speaker device number (Enter for default): ").strip()
    print("Wear headphones and speak for three seconds.")
    data = sd.rec(
        48000,
        samplerate=16000,
        channels=1,
        device=int(mic) if mic else None,
        blocking=True,
    )
    print(f"Peak input level {float(np.abs(data).max()):.1%}. Playing your recording.")
    sd.play(data, 16000, device=int(out) if out else None, blocking=True)


if __name__ == "__main__":
    main()
