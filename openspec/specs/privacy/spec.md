# Privacy Specification

## Purpose
Keep health data private to its owner.

## Requirements

### Requirement: Owner-only access
The app MUST require sign-in, and SHALL show entries, photos and measurements only to the user who recorded them.

#### Scenario: Signed-out visitor
- **WHEN** someone who is not signed in opens any entry or photo address
- **THEN** no health data is shown

### Requirement: Limited sharing for recognition
The app SHALL send only the food photo to a recognition service, and MUST NOT send symptoms, bowel movements, measurements or identity with it.

#### Scenario: Photo recognised
- **WHEN** a food photo is sent for recognition
- **THEN** the request carries no other health data and no identity

### Requirement: Export and delete
The app SHALL let the user export all their data and permanently delete it.

#### Scenario: Data deleted
- **WHEN** the user confirms deleting everything
- **THEN** all entries, photos and measurements are removed
