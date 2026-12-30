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

### Requirement: Notice and choice about recognition
The app SHALL tell the user, before they pick a photo, that food photos go to an outside AI service, and SHALL let them turn recognition off and on at any time. Recognition is on until the user turns it off. While it is off, the app MUST NOT send any photo to the service, including those of meals saved earlier.

#### Scenario: Told before a photo is sent
- **WHEN** the user opens the screen where photos are picked
- **THEN** it says that meal photos go to an outside AI service and leads to where that can be turned off

#### Scenario: Recognition turned off
- **WHEN** the user has turned recognition off and logs a meal by photo
- **THEN** the photo is not sent to the service

#### Scenario: Turned off while a meal waits
- **WHEN** the user turns recognition off while a saved meal still awaits it, and opens the log while it is among the five newest waiting meals and a recognition turn is available
- **THEN** its photo is not sent, the meal no longer waits, and turning recognition on again does not send it

### Requirement: Assistant access by consent
The app MUST give an assistant access over MCP only after the signed-in user approves that connection, and SHALL let the user revoke it at any time.

#### Scenario: Unapproved connection
- **WHEN** an assistant without the user's approval calls the MCP server
- **THEN** it receives no health data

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
