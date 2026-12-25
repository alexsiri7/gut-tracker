# Sleep Specification

## Purpose
Bring in sleep from Google Health so nothing has to be logged by hand.

## Requirements

### Requirement: Import sleep from Google Health
The app SHALL, once the user connects their Google Health account, import each night's sleep start, end and time asleep, and refresh it at least daily without the user opening the app. A night MUST belong to the day the user woke up.

#### Scenario: New night recorded
- **WHEN** a night's sleep appears in Google Health
- **THEN** it appears in the app within a day, on the day the user woke up

#### Scenario: First connection
- **WHEN** the user connects Google Health for the first time
- **THEN** nights since the user's first log entry are imported

### Requirement: Read sleep only
The app MUST request read-only access to sleep and no other Google Health data.

#### Scenario: Consent shown
- **WHEN** the user connects Google Health
- **THEN** the consent screen lists read access to sleep and no other health data

### Requirement: Work without sleep data
The app SHALL keep working when sleep is missing or the connection has expired, MUST record such nights as unknown, and SHALL show when it needs reconnecting.

#### Scenario: Connection expired
- **WHEN** Google Health refuses access
- **THEN** the Today screen offers to reconnect and all other logging still works

#### Scenario: Tracker not worn
- **WHEN** a night has no sleep data
- **THEN** it is unknown, not a short night
