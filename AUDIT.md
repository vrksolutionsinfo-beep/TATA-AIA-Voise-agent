# Knowledge integration delivery audit

Phase 3 measurements and the updated implementation audit are in [PHASE3.md](PHASE3.md). The results below document the preceding knowledge-integration release.

## Recruitment knowledge integration

The release covers all 36 source topics. Its 31 indexed answers carry 424 question aliases. Five topics use the session flow to handle callback requests, hesitation, refusal, opt-out, wrong numbers and escalation. The test suite passed 120 cases on each of Linux CPython 3.11 and 3.12, including the original workflow and audio tests. Coverage includes every indexed alias, independent mixed-language questions, context-dependent follow-ups, consent interruption, financial claims and attempts to load restricted sources.

In the offline audio probe, five of seven synthetic FAQ utterances reached the intended topic through local synthesis and recognition. In both missed questions the recognizer omitted the word for commission. A subjectless amount or timing question now triggers a request for clarification. The fixture transcripts, expected topics, spoken replies and retrieval timings are in **artifacts/test_reports/recruitment_kb.json**. This small fixture set is not an estimate of real-world recognition accuracy.

## Implemented and exercised

- A real 24 kHz female Telugu ONNX synthesizer generated eleven utterances and the corresponding eleven 8 kHz μ-law simulations. The set includes the full section 28 listening script. No waveform samples reached absolute amplitude 1 in this run. Human evaluation of warmth, pronunciation, maturity and listening comfort is pending.
- A 13-turn synthetic conversation ran candidate speech through local Vosk, the application state machine and SQLite. The test synthesized each agent response, selected both career paths, obtained collection consent, read back the phone number, skipped optional fields, obtained detail confirmation and separately authorized callback. The saved synthetic name, number, city, preference and qualified flag matched the fixture. See **artifacts/test_reports/voice_journey.json**. This journey tests model and workflow integration with waveform buffers.
- A second integration test used continuous timed 16 kHz chunks through the actual voice loop. Silero detected speech during a greeting, the in-memory playback sink cancelled it, and Vosk recognized a do-not-call request. The test requires cancellation within 300 ms of reliable onset. The measured value is in **artifacts/benchmarks/interruption.json**. Device buffering adds latency that this test does not measure.
- The Linux network namespace check ran local recognition, synthesis, VAD, FAQ retrieval, consent and data extraction, database writes and a Tk text-mode session on a virtual display. It exposed only a down loopback interface. The Python audit hook observed zero external socket attempts. See **artifacts/test_reports/network_namespace.txt** and **offline.json**.
- The automated tests exercise role selection, draft FAQ content, consent and callback separation, opt-outs, missing models, missing KB, insufficient memory, disconnected audio, spoken digits, silence, noise, corrections, repeat sessions, and data persistence. **pytest.txt** and **python311.txt** contain the actual results. Device errors and insufficient-memory conditions are injected. Real weights are used for the acoustic integration test.
- The cloud host exposed three AMD EPYC 9V74 cores, about 9.7 GiB RAM and no physical sound devices. In the earlier baseline, runtime preparation for a cached common answer measured about 0.41 seconds from the end of supplied audio to a ready response buffer. Median cached opening retrieval was about 0.18 ms. The sampled process resident size with synthesis and recognition loaded was about 519 MB. A 3.39-second voice sample took about 0.29 seconds to generate with one thread and 0.22 with two. Measurements are in **artifacts/benchmarks/runtime.json**. They exclude physical input/output latency.
- The configured Whisper Base and Tiny implementations loaded real multilingual CTranslate2 weights in CPU INT8 mode. Both failed to return usable transcripts on the three comparison fixtures under the confidence checks. Vosk recognized the name question and part-time explanation more accurately, missed an isolated affirmative, and made errors on the training phrase. The default was changed to Vosk. See **recognition.json** and **offline.json**. One successful journey does not establish 95% field accuracy across speakers, dialects or equipment.

## Target hardware and manual acceptance

The Windows PowerShell installer, pinned Windows dependency set, batch launcher, hardware diagnostics, PortAudio transport and device selectors are included. Physical microphone capture and playback on the user's i5, repeated hot-plug, echo rejection, device-specific interruption, real-speaker transcription accuracy and dispatch-to-first-audible-sample latency require a target-machine test. Use headphones for full duplex. The available evidence does not establish the two-second acoustic target or production voice approval.

## Business material and conditional features

All three recruitment sources are present. The current candidate-facing index is derived from the supplied v1.0 Telugu knowledge base. Owner-only source verification and the slide 11 discrepancy are documented in business_review/INTEGRATION.md. Production representation, claim approval, licensing and fees, exact training duration, promotions, remuneration, contact permissions, DND procedures and retention policy need business review. Compensation amounts and guaranteed appointments are excluded from the draft.

Hima's public model cards did not establish commercial permission for the proposed voices and training data. No Hima samples were generated or ranked. Indic Tiny is the provisional female engine. The optional local LLM remains disabled and unevaluated on the target PC.

## Functional limits

The deterministic engine supports known Telugu and mixed-language intents and limited Romanized aliases. Structured extraction works best with individual answers or labeled multi-field utterances. Relative time handling supports common today/tomorrow and explicit ISO-date patterns. Ambiguous times prompt clarification. The fallback does not resolve arbitrary questions or natural-language corrections. Unresolved follow-up is tracked by category once consent has been given. Sessions use application-level limits, without a system-wide single-instance lock or encrypted storage. OS account protection applies to the database. Suppression can identify future contact only if a trusted or confirmed number exists.

Telephone transport, production campaigns and scheduling integrations are outside this phase. The local transport contract and PCM conversion utilities provide the integration boundary.
