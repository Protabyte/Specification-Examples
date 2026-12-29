Feature: Weather observation by US ZIP code
  Scenario: Fresh observation from a synthetic provider
    Given a valid five-digit ZIP code
    And a matching provider observation no older than 900 seconds
    When current weather is requested
    Then the response contains the observation and its source
    And the synthetic provider is called exactly once

  Scenario: Invalid ZIP code
    Given an invalid ZIP code
    When current weather is requested
    Then the response indicates INVALID_ZIP
    And the provider is not called

  Scenario: Provider unavailable
    Given a valid ZIP code
    And the provider cannot supply an observation
    When current weather is requested
    Then the response indicates PROVIDER_UNAVAILABLE
    And no weather fields are returned

  Scenario: Stale observation
    Given a valid ZIP code
    And a matching observation older than 900 seconds
    When current weather is requested
    Then the response indicates STALE_OBSERVATION
    And no weather fields are returned

  Scenario: Corrupt observation
    Given a valid ZIP code
    And the provider returns invalid data
    When current weather is requested
    Then the response indicates INVALID_PROVIDER_DATA
    And no weather fields are returned
