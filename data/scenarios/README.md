# Demo mission scenario

`demo_mission.json` is simulated ground truth for MISSION-001 and DRONE-01 on 2026-11-06 (Asia/Kolkata, offset +05:30). It is not output from a vision-language model and not a recording from a live drone.

A `track_id` is the simulated object's identity because the file says so. Matching words in a description do not make two tracks the same object. `person_02` is a different track from `person_01`.

Coordinates are a fictional industrial yard: the main gate is near latitude 18.52043, longitude 73.85674. The warehouse is a short distance northeast. Altitude is the drone's height above the site in meters.

The file has 12 frames. Eleven times come from the three stories below. FRAME-008 (12:05:00) is an empty gate between the vehicle's exit and its second entry. It adds no observation, so it does not add a visit, an exit, or a loiter.

## Scenario A — loitering

| Frame | Time | track_id | activity | zone |
| --- | --- | --- | --- | --- |
| FRAME-001 | 00:00:00 | person_01 | standing | main_gate |
| FRAME-002 | 00:00:30 | person_01 | standing | main_gate |
| FRAME-003 | 00:01:00 | person_01 | standing | main_gate |
| FRAME-004 | 00:01:30 | person_01 | walking | main_gate |

Ground truth: `person_01` stands at the main gate from 00:00:00 through 00:01:00. That continuous standing duration is 60 seconds. At 00:01:30 the activity is `walking`, so the standing episode has ended. Color is null because none was supplied.

Expected outcome when rules exist: one loitering event for `person_01` at `main_gate`, duration 60 seconds, ending before FRAME-004.

## Scenario B — repeated vehicle entry

| Frame | Time | track_id | activity | zone |
| --- | --- | --- | --- | --- |
| FRAME-005 | 12:00:00 | vehicle_01 | entering | main_gate |
| FRAME-006 | 12:00:30 | vehicle_01 | inside | main_gate |
| FRAME-007 | 12:02:00 | vehicle_01 | exiting | main_gate |
| FRAME-008 | 12:05:00 | none | empty observations | main_gate |
| FRAME-009 | 12:15:00 | vehicle_01 | entering | main_gate |

Ground truth: one simulated blue vehicle, `vehicle_01`, enters at 12:00:00, is inside at 12:00:30, exits at 12:02:00, and enters again at 12:15:00. FRAME-008 keeps the two visits apart without a third movement.

Expected outcome when rules exist: two entries for the same `vehicle_01` at `main_gate` (12:00:00 and 12:15:00), with one exit at 12:02:00 between them.

## Scenario C — normal activity

| Frame | Time | track_id | activity | zone |
| --- | --- | --- | --- | --- |
| FRAME-010 | 14:00:00 | person_02 | walking | warehouse |
| FRAME-011 | 14:00:10 | person_02 | walking | warehouse |
| FRAME-012 | 18:00:00 | none | empty observations | main_gate |

Ground truth: `person_02` walks through the unrestricted warehouse zone at 14:00:00 and 14:00:10. The span is 10 seconds and the activity is walking, not standing. FRAME-012 is an empty scene.

Expected outcome when rules exist: no loitering alert and no vehicle-entry alert from these three frames.

## What a later VLM must match

Tomorrow a vision model can replace this file as the producer of observations. It should emit the same fields the pipeline will store: `object_type`, `track_id`, `color`, `activity`, and `confidence` on each frame, joined to that frame's `frame_id`, timestamp, and telemetry. `track_id` must still come from the tracker, not from reading the description. Real model confidence may be below 1.0. In this file confidence is 1.0 because the rows are the test answer key.
