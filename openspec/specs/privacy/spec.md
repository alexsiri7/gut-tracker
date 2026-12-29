# Privacy Specification

## Purpose
Keep health data private to its owner.

## Requirements

### Requirement: Owner-only access
The app MUST require sign-in, and SHALL show entries, photos, measurements and sleep only to the user who recorded them.

#### Scenario: Signed-out visitor
- **WHEN** someone who is not signed in opens any entry or photo address
- **THEN** no health data is shown

### Requirement: Limited sharing for recognition
The app SHALL send only the food photo to an AI recognition service, with any location data removed, and MUST NOT send symptoms, bowel movements, measurements, sleep or identity with it.

#### Scenario: Photo recognised
- **WHEN** a food photo is sent for recognition
- **THEN** the request carries no location, no other health data and no identity

### Requirement: Assistant access by consent
The app MUST give an assistant access over MCP only after the signed-in user approves that connection, MUST end that access 90 days after approval, SHALL show when each assistant was last used and when its access ends, and SHALL let the user revoke it at any time.

#### Scenario: Unapproved connection
- **WHEN** an assistant without the user's approval calls the MCP server
- **THEN** it receives no health data

#### Scenario: Access ended
- **WHEN** 90 days have passed since the user approved an assistant
- **THEN** its next request is refused until the user approves it again

#### Scenario: Assistant use shown
- **WHEN** the user opens Settings after a connected assistant used its access
- **THEN** it shows when that assistant was last used and when its access ends

#### Scenario: Access revoked
- **WHEN** the user revokes a connected assistant
- **THEN** its next request is refused

### Requirement: Disconnect Google Health
The app SHALL let the user disconnect Google Health at any time, and MUST then stop importing and discard its access.

#### Scenario: Disconnected
- **WHEN** the user disconnects Google Health
- **THEN** no further sleep is imported and the stored access is removed

### Requirement: Export and delete
The app SHALL let the user export all their data and permanently delete it. Deleting everything MUST also disconnect Google Health, discard its access and revoke every assistant.

#### Scenario: Data deleted
- **WHEN** the user confirms deleting everything
- **THEN** all entries, photos, measurements and imported sleep are removed

#### Scenario: Connections after deletion
- **WHEN** the user has deleted everything
- **THEN** no further sleep is imported, and a previously approved assistant is refused
