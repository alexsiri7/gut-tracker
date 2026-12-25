# Chat Access Specification

## Purpose
Let the user discuss their results with an AI assistant, through an MCP server, or a file where MCP is not available.

## Requirements

### Requirement: Read the log over MCP
The app SHALL offer an MCP server through which a connected assistant can read the user's meals, drinks, gut checks, weekly measures and sleep for any date range.

#### Scenario: Assistant reads a week
- **WHEN** a connected assistant asks for the last seven days
- **THEN** it receives every entry in that range with its time, and each night's sleep

#### Scenario: Days with nothing logged
- **WHEN** the range includes days without a symptom rating or sleep data
- **THEN** those are reported as unrated or unknown, not as good days or short nights

### Requirement: Read suspects over MCP
The MCP server SHALL return each suspect with the same with and without counts, and the same thin-evidence label, that the app shows.

#### Scenario: Assistant asks about onion
- **WHEN** a connected assistant asks for suspects
- **THEN** onion's counts and label match the Suspects screen

### Requirement: Mark unchecked and unconfirmed food
The MCP server SHALL mark foods the user has not checked and hidden ingredients the user has not confirmed.

#### Scenario: Unconfirmed garlic
- **WHEN** a meal has garlic unconfirmed
- **THEN** the assistant receives it as unconfirmed, not as eaten

### Requirement: Read-only access
The MCP server MUST NOT add, change or delete any entry.

#### Scenario: Available tools
- **WHEN** an assistant lists the server's tools
- **THEN** none of them changes data

### Requirement: Export for chat
The app SHALL export a chosen date range as one readable text file, holding the same entries and suspects as the MCP server and no photos.

#### Scenario: Last four weeks exported
- **WHEN** the user exports the last four weeks
- **THEN** the user gets one file that can be attached to a chat
