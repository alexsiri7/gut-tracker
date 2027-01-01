# Privacy Specification

## Purpose
Keep health data private to its owner.

## Requirements

### Requirement: Owner-only access
The app MUST require sign-in, and SHALL show entries, photos, measurements and sleep only to the user who recorded them.

#### Scenario: Signed-out visitor
- **WHEN** someone who is not signed in opens any entry or photo address
- **THEN** no health data is shown

### Requirement: Only accounts the operator allows
For access through the app and its MCP server, the app MUST let in only a signed-in user whose email address is confirmed and is on the operator's allowed list, as an address or as part of a whole domain, and MUST refuse an assistant whose owner does not meet this. It SHALL offer a refused user another account.

#### Scenario: Account not on the list
- **WHEN** someone signs in with an address that is not on the allowed list
- **THEN** the app says that this address has no access, shows no health data and offers to use another account

#### Scenario: Address not confirmed
- **WHEN** someone signs in with an address on the allowed list that is not confirmed
- **THEN** they are refused in the same way

#### Scenario: Assistant of an owner taken off the list
- **WHEN** an approved assistant calls the MCP server after its owner was taken off the allowed list
- **THEN** its request is refused

### Requirement: Limited sharing for recognition
The app SHALL send only the food photo to an AI recognition service, with any location data removed, and MUST NOT send symptoms, bowel movements, measurements, sleep or identity with it.

#### Scenario: Photo recognised
- **WHEN** a food photo is sent for recognition
- **THEN** the request carries no location, no other health data and no identity

### Requirement: Choice about photo recognition
The app SHALL say that meal photos go to an outside AI service where the user picks one, and SHALL let the user turn recognition off and on at any time. Recognition is on until the user turns it off. While it is off, or the app cannot tell what the user chose, the app MUST NOT send a photo to the service.

#### Scenario: Told before a photo is sent
- **WHEN** the user is about to take or choose a meal photo
- **THEN** the app says that meal photos go to an outside AI service, and leads to where this can be turned off

#### Scenario: Recognition turned off
- **WHEN** the user has turned recognition off and photographs a meal
- **THEN** the photo is not sent to the service

#### Scenario: Turned off while a meal waits
- **WHEN** the user turns recognition off while a saved meal still awaits it
- **THEN** the meal stops waiting, and its photo is not sent if the user turns recognition on again

#### Scenario: Choice cannot be read
- **WHEN** the app cannot read what the user chose
- **THEN** no photo is sent, and a saved meal that awaits recognition keeps waiting

#### Scenario: Choice after deleting everything
- **WHEN** the user who turned recognition off asks to delete everything
- **THEN** the app says before they confirm that recognition is on again afterwards, and it is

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

### Requirement: Informed approval of an assistant
When an assistant asks for access, the app SHALL show the user the name the assistant gives itself, the host the answer goes to, and what it could read, including the user's email address. The answer MUST go only to an address that the assistant registered and that uses HTTPS or is on the user's own device. An approval MUST give out only a code that works once, within 10 minutes, and for the assistant that asked.

#### Scenario: Assistant asks for access
- **WHEN** an assistant sends the user to the app to approve it
- **THEN** the page shows its claimed name, the host the answer goes to, and that it could read the log, sleep, suspects and email address

#### Scenario: Unsafe return address
- **WHEN** an assistant registers a return address that neither uses HTTPS nor is on the user's own device
- **THEN** it is refused

#### Scenario: Code used again
- **WHEN** an approval code is used a second time, more than 10 minutes after the approval, or by another assistant
- **THEN** it gives no access

### Requirement: Encrypted Google Health access
The app MUST store its access to Google Health encrypted and bound to its owner, so that a copy of the stored data alone does not reveal it.

#### Scenario: Stored data copied
- **WHEN** someone has a copy of the stored connection but not the encryption key
- **THEN** the copy does not reveal the access

### Requirement: Recognition in the EU
The app MUST send food photos for recognition only to the recognition service's EU address, and MUST ask it for a model hosted in the EU.

#### Scenario: Photo sent
- **WHEN** a food photo is sent for recognition
- **THEN** the request goes to the service's EU address and names an EU-hosted model

### Requirement: Imported nights outlast the connection
The app SHALL keep the nights it has already imported when the user disconnects Google Health, until the user deletes everything, and SHALL say so where the user disconnects.

#### Scenario: Nights after disconnecting
- **WHEN** the user disconnects Google Health after nights were imported
- **THEN** those nights are still shown and still count in suspects

### Requirement: Account outlasts the data
Deleting everything MUST NOT delete the user's sign-in account, which other apps share. The app SHALL say that the account stays before the user confirms.

#### Scenario: Asked to confirm
- **WHEN** the user asks to delete everything
- **THEN** the app says that their account stays before they confirm

#### Scenario: Signing in after deletion
- **WHEN** the user signs in after deleting everything
- **THEN** the same account opens an empty log

### Requirement: No sensitive data in logs
What the app logs about a failed request to its database, the recognition service or Google MUST NOT contain health data, photos, recognition results or access credentials.

#### Scenario: Service refuses a request
- **WHEN** one of these services answers a request with an error
- **THEN** the log can name the request and its status or error code, but not the content of the request or the answer

### Requirement: Protection in the browser
The app SHALL tell the browser not to store answers that hold health data, not to show the app inside another page, to load content only from the app itself and its Supabase project, and to use only HTTPS for the app.

#### Scenario: Health data loaded
- **WHEN** the browser loads the user's entries or a photo
- **THEN** the answer tells it not to store them

#### Scenario: Shown inside another site
- **WHEN** another site tries to show the app inside its own page
- **THEN** the app's answer tells the browser to refuse

### Requirement: Limit refused access checks
The app SHALL limit access checks that do not let the caller in to 60 at once and one more each second after that, and SHALL answer further attempts with "too many requests". A user or assistant let in since the app last started MUST have a limit of its own, so that attempts that do not name that user or assistant cannot lock it out.

#### Scenario: Flood of unknown callers
- **WHEN** callers with made-up credentials that do not name an existing user or assistant have used up the limit
- **THEN** further such callers are told to slow down, and a user who was let in before still gets in

### Requirement: Safe photo uploads
The app SHALL re-encode a picked photo as a JPEG on the phone before uploading it. For uploads through the app, it MUST refuse any upload that is larger than 10 MB or does not start as a JPEG, and MUST remove location and all other metadata not needed to show the image before storing it; it MUST also remove that metadata before showing a stored photo through the app.

#### Scenario: Photo with a location
- **WHEN** a photo uploaded through the app says where it was taken and which way up it is shown
- **THEN** it is stored without the location and is still shown the right way up

#### Scenario: Upload refused
- **WHEN** an upload through the app is larger than 10 MB or does not start as a JPEG
- **THEN** it is refused and not stored
