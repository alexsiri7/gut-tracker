# Food Logging Specification

## Purpose
Log what was eaten from a photo, with AI filling in the entry, and capture likely trigger ingredients.

## Requirements

### Requirement: Log food by photo
The app SHALL let the user log a meal, snack or drink by taking or choosing a photo, recording the time it was eaten.

#### Scenario: Meal photographed
- **WHEN** the user takes a photo of a meal and saves it after recognition has succeeded
- **THEN** the meal appears in today's log with its photo, name, foods and time

#### Scenario: Earlier photo chosen
- **WHEN** the user logs a meal from an existing photo
- **THEN** the user can set the time the meal was eaten before saving

### Requirement: Fill in the entry with AI
Unless the user turned recognition off, the app SHALL use AI to fill in the entry from the photo: a name for the dish, each food it recognises, a rough portion (small, medium or large) and the trigger ingredients it can see. It MUST let the user correct any of these before or after saving.

#### Scenario: Several foods in one photo
- **WHEN** a photo shows a curry, rice and a glass of milk
- **THEN** the entry lists all three foods without the user typing

#### Scenario: Wrong suggestion
- **WHEN** the user removes a suggested food or ingredient and saves
- **THEN** the meal is stored without it

#### Scenario: Corrected later
- **WHEN** the user edits a saved meal
- **THEN** the corrected foods and ingredients replace the earlier ones everywhere, including in suspects

### Requirement: Save without waiting
The app SHALL let the user save as soon as the photo is taken, and finish recognition afterwards. Recognition that ends later MUST NOT change anything the user has entered or restore anything the user has removed.

#### Scenario: Saved before recognition ends
- **WHEN** the user saves while recognition is still running
- **THEN** the meal is logged with its photo and time, and its foods are filled in when recognition ends and marked as not yet checked by the user

#### Scenario: Edited before recognition ends
- **WHEN** the user adds or removes a food while recognition is still running
- **THEN** the finished recognition keeps the added food and does not restore the removed one

### Requirement: Check recognised foods
The app SHALL treat recognised foods as not yet checked until the user accepts or corrects them. Saving a meal while its recognised foods are shown counts as accepting them, and the user MUST be able to accept the foods of a saved meal without changing them.

#### Scenario: Shown and saved
- **WHEN** the user saves a meal while its recognised foods are shown
- **THEN** those foods are checked

#### Scenario: Correct result accepted later
- **WHEN** the user accepts the unchecked foods of a saved meal without changes
- **THEN** they are no longer marked as not yet checked

### Requirement: Limit recognitions
The app SHALL allow each user at most 200 recognitions in a UTC day, and run at most 8 at once for all users together. The day's count MAY start again when the app restarts. Beyond either limit the app MUST still let the user save the meal, and a saved meal that awaits recognition MUST keep waiting.

#### Scenario: Daily limit reached
- **WHEN** a user who has had 200 recognitions that UTC day photographs another meal
- **THEN** the photo is not recognised, and the user can add foods by hand and save

#### Scenario: Saved meal over the limit
- **WHEN** a saved meal still awaits recognition and the user has reached the daily limit
- **THEN** it keeps waiting, and is tried again when the user opens Today

### Requirement: Ask about hidden ingredients
The app SHALL ask about likely trigger ingredients that a photo cannot show, such as onion or garlic in a sauce, and MUST NOT record them as present unless the user confirms them.

#### Scenario: Hidden ingredient confirmed
- **WHEN** the user confirms garlic for a pasta dish
- **THEN** the meal is stored with garlic

#### Scenario: Hidden ingredient unanswered
- **WHEN** the user saves without confirming a hidden ingredient
- **THEN** the ingredient is stored as unconfirmed, not as present

### Requirement: Save without recognition
The app SHALL save the meal even when photo recognition fails, is unavailable or is turned off.

#### Scenario: Recognition fails
- **WHEN** foods cannot be recognised
- **THEN** the photo and time are saved and the user can add foods and ingredients by hand

#### Scenario: Recognition is off
- **WHEN** the user has turned recognition off and photographs a meal
- **THEN** the photo and time are saved and the user can add foods and ingredients by hand
