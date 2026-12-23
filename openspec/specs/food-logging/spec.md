# Food Logging Specification

## Purpose
Log what was eaten from a photo, with little typing, and capture likely trigger ingredients.

## Requirements

### Requirement: Log food by photo
The app SHALL let the user log a meal or snack by taking or choosing a photo, recording the time it was eaten.

#### Scenario: Meal photographed
- **WHEN** the user takes a photo of a meal and saves it
- **THEN** the meal appears in today's log with its photo, a suggested name and the time

#### Scenario: Earlier photo chosen
- **WHEN** the user logs a meal from an existing photo
- **THEN** the user can set the time the meal was eaten before saving

### Requirement: Suggest visible ingredients
The app SHALL suggest trigger ingredients it recognises in the photo, and MUST let the user add or remove any of them before saving.

#### Scenario: Wrong suggestion
- **WHEN** the user removes a suggested ingredient and saves
- **THEN** the meal is stored without that ingredient

### Requirement: Ask about hidden ingredients
The app SHALL ask about likely trigger ingredients that a photo cannot show, such as onion or garlic in a sauce, and MUST NOT record them as present unless the user confirms them.

#### Scenario: Hidden ingredient confirmed
- **WHEN** the user confirms garlic for a pasta dish
- **THEN** the meal is stored with garlic

#### Scenario: Hidden ingredient unanswered
- **WHEN** the user saves without confirming a hidden ingredient
- **THEN** the ingredient is stored as unconfirmed, not as present

### Requirement: Save without recognition
The app SHALL save the meal even when photo recognition fails or is unavailable.

#### Scenario: Recognition fails
- **WHEN** ingredients cannot be recognised
- **THEN** the photo and time are saved and the user can add ingredients by hand
