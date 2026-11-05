# Drone Security Analyst — Feature Specification

**Status:** specification only. No processing pipeline is implemented yet.  
**Current input:** simulated text descriptions of video frames and simulated object track IDs.  
**Not in this version:** a vision-language model (VLM), a live drone connection, and production deployment. Those are later stages.

## 1. Purpose

An industrial property owner needs to know what happened on site without watching every minute of drone video. This system watches a drone mission, ties each frame to the drone’s position and time, notices security-relevant events, raises an alert, and keeps the record searchable afterward.

The value is a time-ordered security log: who or what was seen, where the drone was, and which rule fired. Staff can answer questions such as “what entered the yard after 02:00?” from stored observations instead of replaying video by hand.

## 2. Core functional requirements

### FR-01 — Structured observations from frames and telemetry

Process simulated drone video frames and associated timestamped telemetry into structured observations.

Each observation is one frame’s record. It keeps the supplied mission ID, drone ID, and frame ID, an ISO 8601 timestamp with timezone, the drone telemetry for that time, the simulated scene description, and the simulated objects in the frame. Object identity is the supplied `track_id`. The system does not invent an identity from the description text.

### FR-02 — Cross-frame context and rule-based alerts

Maintain object context across frames and generate alerts using predefined security rules.

Context follows the same `track_id` from frame to frame. Rules are fixed and deterministic: the same stored observations always produce the same alerts. An alert names the rule, the track, the frame, the time, and the location. Natural-language wording is evidence text only. It is never used to decide which object is which.

### FR-03 — Searchable frame and observation index

Index individual frames and observations so users can search historical data by timestamp, location, and object.

A query can filter by time range, by location (site zone or drone position), and by object (`track_id` and object category carried on the track). Results come from stored rows, ordered by time. Running the same scenario again does not insert a second copy of a frame, observation, or alert.

## 3. Assumptions

- Input is a local scenario file prepared for this prototype. It is not a live video stream.
- Every frame includes a stable `frame_id`, `mission_id`, and `drone_id`.
- Every simulated object that must be tracked includes a stable `track_id` and a category such as `person` or `vehicle`. The description text may be incomplete or wrong; the track ID is the identity.
- Timestamps are ISO 8601 and include a timezone offset or `Z`.
- Telemetry for a frame shares that frame’s timestamp. Synchronization checks the pairing. It does not guess a match across a large time gap.
- Security rules and site zones are defined before a run. The prototype does not learn new rules from footage.
- One local SQLite database is enough for a single operator on one machine.
- “Video” in this version means a text stand-in for a frame, plus structured tracks. No pixels are decoded.

## 4. Scope boundaries

**In scope for the current prototype**

- Simulated scenario files.
- Validation of required IDs, timestamps, telemetry, and tracks.
- Idempotent storage of frames, observations, track context, and alerts.
- A small set of predefined security rules.
- Lookup by timestamp, location, and object.

**Out of scope until a later stage**

- Calling a VLM, or claiming that one is running.
- Connecting to a real drone, flight controller, or video link.
- Cloud hosting, multi-user login, a web frontend, and production monitoring.
- A LangGraph (or any other) analyst agent. Historical question-answering over the database is a later stage.
- Inferring identity from prose, faces, license plates, or appearance.

## 5. Acceptance criteria

These are the checks that define “done” for the current prototype. They are written so they can be measured with tests and a repeatable scenario. They are not claims that the checks already pass.

| ID | Requirement | Pass condition |
| --- | --- | --- |
| AC-01 | FR-01 | A valid scenario with N frames produces N stored observations. Each row has `mission_id`, `drone_id`, `frame_id`, an ISO 8601 timestamp with timezone, telemetry, and only the `track_id` values supplied in the file. |
| AC-02 | FR-01 | A scenario that omits a required ID, uses a timestamp without timezone, or omits `track_id` on an object is rejected with an error. No partial duplicate of that frame is stored. |
| AC-03 | FR-01, FR-03 | Processing the same scenario a second time inserts 0 new frames, 0 new observations, and 0 new alerts. |
| AC-04 | FR-02 | A scripted case that should trip one predefined rule produces exactly one alert for that rule, `track_id`, and triggering frame. A second run does not add another alert. |
| AC-05 | FR-02 | Two objects that share similar description text but have different `track_id` values stay separate in context and in alerts. |
| AC-06 | FR-03 | A time-range query returns only observations inside that range, sorted by timestamp. A location query and a `track_id` query each return only the matching rows. |
| AC-07 | Honesty of scope | Documentation and command output describe the input as simulated. They do not describe a VLM, a live drone, or a production deployment as present. |
