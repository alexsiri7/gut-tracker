# Gut Check Specification

## Purpose
Record how the gut feels, and bowel movements, in a few taps.

## Requirements

### Requirement: Rate symptoms
The app SHALL let the user rate pain, bloating and urgency from 0 (none) to 3 (severe), recording the time.

#### Scenario: Symptoms saved
- **WHEN** the user rates bloating 2 and saves
- **THEN** the log shows moderate bloating with the time

### Requirement: Record a bowel movement
The app SHALL let the user optionally record a bowel movement by Bristol stool type, 1 to 7, with a short description of the chosen type.

#### Scenario: Type recorded
- **WHEN** the user picks type 4 and saves
- **THEN** a type 4 bowel movement is logged with the time

#### Scenario: Type skipped
- **WHEN** the user saves without picking a type
- **THEN** only the symptom ratings are logged

### Requirement: Say when to see a GP
The app SHALL offer a page listing signs that need a GP rather than a tracker, including blood in stool, unexplained weight loss and a lasting change in bowel habit, and MUST NOT present itself as diagnosing any condition.

#### Scenario: Page opened
- **WHEN** the user opens the page from the gut check
- **THEN** those signs are listed with advice to contact a GP
