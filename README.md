# Durga · Telugu recruitment voice agent

Durga runs a single recruitment conversation on a local CPU. The desktop application captures a microphone, detects speech with Silero ONNX, transcribes Telugu, selects a response from the recruitment flow and local FAQ, and plays the Indic Tiny Telugu female speaker. Text mode exercises the same state machine and SQLite repository. Internet access is used by the installer.

## Phase 3 on Windows

Install 64-bit Python 3.11 with Tk and the Python launcher. Extract the ZIP into a writable folder, open **install.bat**, and allow setup to finish. The installer downloads dependencies and selected speech models, checks package compatibility, loads both local models, runs tests and opens Durga. Later, use **start.bat**. Open **test-headset.bat** for a three-second microphone recording and immediate local playback. This utility keeps audio in memory. The **Audio & preview** tab lets you select devices, choose a numeric speed and compare the two female voices by playing the supplied WAVs.

See **PHASE3.md** for the recognition results, benchmark definitions and target-laptop acceptance status. The runtime uses the Indic Tiny female speaker. Padmavathi is included as listening samples for comparison. The independent LLM experiment is offline and disabled in the application.

## Start on Windows

Install Python 3.11 x64 with Tk and the Python launcher. Extract the project to a directory you can write to. Open PowerShell there and run:

~~~powershell
.\scripts\setup_windows.ps1
~~~

Setup creates a project virtual environment, installs locked Windows dependencies, fetches and checks the two selected model packages, initializes the per-user database, tests the application, generates samples and launches the GUI. For subsequent sessions run **start.bat**. Select **Voice**, choose the microphone and speaker under **Audio & preview**, wear a headset, and press **Start**. Use **Pause / resume**, **End**, or **Reset** as needed. The preview tab plays native 24 kHz and simulated 8 kHz μ-law samples. Use **Text** to type Telugu, supported English phrases or Romanized aliases. Terminal text mode is available with:

~~~powershell
.\.venv\Scripts\python.exe -m app.main --text
~~~

The setup script and startup batch file target Windows. Tests were run with Linux CPython 3.11 and 3.12. A Windows dependency lock was resolved. Windows installation, device drivers, microphone permissions and physical playback remain to be verified on the target computer. Run **scripts/diagnose_hardware.ps1** for target hardware and device details.

## Speech models and configuration

Indic Tiny runs its upstream ONNX inference code from a revision-pinned local model directory, using its documented female speaker. Vosk Telugu small 0.42 is the default recognizer after fixture testing. Whisper Base/Tiny multilingual INT8 are available in the model selector after installing them with the following command, replacing base with tiny as needed:

~~~powershell
.\scripts\download_models.ps1 -Recognizer base
~~~

Edit **config/settings.json** for name, voice speed, CPU threads, knowledge path, retrieval threshold, timing and retention. Style preferences describe the desired voice. Speed and the female speaker selection are supported synthesis parameters. Edit **config/pronunciation.json** for additional pronunciations. The voice frontend expands numerals, and the application explicitly spells out mobile digits. The optional LLM is disabled. Session timing adjustments in the GUI last for the current process.

## Knowledge, consent and records

The candidate-facing index now derives from the supplied Telugu Recruitment Knowledge Base v1.0. It contains 31 sourced FAQ answers. Five further topics use the conversation workflow for callback, refusal, opt-out, wrong numbers and unsupported questions. Telugu, English, code-mixed and Romanized aliases are matched locally. Short follow-ups use the preceding subject where it resolves their meaning. An interruption preserves the pending consent or field question. The supplied TXT is designated for controlled testing. The three original sources and an owner-only discrepancy note are in **business_review/**. The runtime does not retrieve from this directory. Current compensation, incentives, recruitment claims and affiliation still require authorization.

Details are collected after explicit permission. A microphone supplies no dialed number. The agent requests a number, reads it back, masks it in the summary, asks for corrections and obtains separate callback permission. Candidate-provided times are normalized to Asia/Kolkata when supported. The application records preferences without booking an appointment. For a correction in text mode use a label, for example `city: విజయవాడ`. Multiple labeled details may be supplied together. Optional questions can be skipped with `skip` or `చెప్పడం ఇష్టం లేదు`.

SQLite lives in the current user's **%LOCALAPPDATA%\DurgaLocal** or **~/DurgaLocal**. Access relies on the OS account and its directory permissions. The database is unencrypted. The default retention period for leads and anonymous outcomes is 30 days, applied on repository startup. Opt-out digests are retained separately. A numberless opt-out ends the conversation and records an anonymous disposition. Raw recordings and persistent transcripts are disabled. The desktop shows transcripts in memory. Reset clears the conversation view. Exported CSVs contain personal information and have their own retention lifecycle.

~~~powershell
.\.venv\Scripts\python.exe -m app.main --export leads.csv
.\.venv\Scripts\python.exe -m app.main --delete CANDIDATE_ID
~~~

## Verification and limitations

Run these commands from the project root in the activated environment.

~~~text
python -m pytest -q
python -m scripts.generate_voice_samples
python -m scripts.verify_offline
python -m scripts.verify_recruitment_kb
python -m scripts.voice_journey
python -m scripts.measure_runtime
python -m scripts.benchmark
~~~

The last benchmark requires both optional Whisper models. The offline verification uses a Python socket audit guard. The delivered Linux verification also ran in a new network namespace containing only a down loopback interface. On Windows, disconnect the network after installation and repeat verification. Test results and transcripts from synthetic fixtures are in **artifacts/test_reports**. Timings, memory and character errors are in **artifacts/benchmarks**. **AUDIT.md** describes acceptance status.

The recognizers can miss short words, names, numbers and English loanwords. Uncertain confirmation asks the candidate to repeat. Scripted fixtures do not estimate accuracy on real candidates. A headset isolates speaker output from the microphone. The playback-reference filter suppresses strongly correlated speaker leakage. Reverberant rooms and double talk still require headset testing. Listen to **artifacts/voice_samples/comparison_script.wav** and its telephone simulation before approving any voice. Score intelligibility, brand and loanword pronunciation, pacing, warmth and clipping with Telugu-speaking reviewers.

## Integration boundary

**app/audio.py** defines the capture/playback interface and cancellable session loop. **app/transport.py** provides trusted session metadata and stateful PCM16, A-law and μ-law input conversion. A future authorized telephone adapter would provide capture, playback cancellation, lifecycle events and trusted numbers. There is no telephone SDK, dialing or bulk campaign path. Production deployment requires authorization to represent the company, approved recruitment claims and contact lists, and review of licensing, commercial communication, DND, privacy, recording and retention requirements.

For the optional Telugu-fine-tuned Whisper recognizer, open PowerShell in the extracted project folder and run `.\scripts\download_models.ps1 -Recognizer telugu-small`. Choose **telugu-small** in **Audio & preview** before starting a voice session. The model download is about 248 MB. Consent and phone readback still pass through the deterministic state machine.

Alternatively, after initial installation, double-click **install-telugu-small.bat** to add the same optional model.
