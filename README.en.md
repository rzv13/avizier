<p align="center">
  <img src="custom_components/avizier/brand/icon.png" width="128" alt="Avizier">
</p>

<h1 align="center">Avizier</h1>

<p align="center">
  Building maintenance bills from <a href="https://www.e-bloc.ro">e-bloc.ro</a> (Romania), in Home Assistant.
</p>

<p align="center"><a href="README.md">Română</a> · English</p>

See what you owe and when it is due, follow monthly costs, and send meter readings without opening the app.

- **Works with two-step verification**, using the code sent by email.
- **Does not store your password.** It is used once, to sign in.
- **No middleman:** Home Assistant talks directly to e-bloc.ro.
- **Several properties:** apartments, parking spaces and storage units, in one or more associations.

> Independent project, not affiliated with Xisoft or e-bloc.ro. It uses the [API publicly documented by Xisoft](https://www.xisoft.net/articol_api_ebloc.php).

## Installation

**Home Assistant 2026.11 or newer**

1. Go to **Settings → Marketplace → Add from link**.
2. Paste `https://github.com/rzv13/avizier` and select **Add**.
3. Install **Avizier**, then restart Home Assistant.

**Home Assistant 2026.10:** in HACS, add the same address under **Custom repositories**, type *Integration*.

**Manual:** copy `custom_components/avizier` to `/config/custom_components/` and restart.

## Setup

1. **Settings → Devices & services → Add integration → Avizier**.
2. Enter your e-bloc.ro email and password.
3. If two-step verification is on, enter the code sent by email.
4. Pick the properties to track.

Was the account created with Google, Facebook or Apple? Set a password on e-bloc.ro first.

The integration options (⚙) let you change the properties, the language, the update interval (6–24 hours, 12 by default) and a meter number that is missing or wrong.

### Language

Avizier is available in Romanian and English. It follows the Home Assistant language by default, or you can fix it with **Sensor language**. This changes device and sensor names and error messages. Existing entity IDs stay the same, so dashboards and automations are not affected. Forms, details and Yes/No states follow the language of your Home Assistant profile.

## What you get

| Device | Entities |
|---|---|
| **e-bloc account** | total to pay, all properties |
| **Property** | to pay now, maintenance cost for the latest month (with history), unpaid months, last payment, declared persons, a reading for each meter |
| **Association** | payment deadline, latest bill month, reading period, open requests, contact details (disabled by default) |

"To pay now" is the remaining balance: it becomes 0 once the payment is recorded. If e-bloc.ro does not respond, sensors become unavailable, not 0.

### Sending a meter reading

For meters you are allowed to edit:

1. Enter the value in **New reading to send**.
2. Press **Send reading to e-bloc**.

Nothing is sent until you press the button. Values lower than the previous reading are refused. Meters that require a photo can only be reported from the e-bloc app. The number of persons is declared the same way.

## Privacy

- The password is hashed and sent only to e-bloc.ro, over HTTPS. It is not stored.
- The e-bloc session is kept in Home Assistant, so also in its backups. It expires after 90 days without use and is closed when you delete the integration.
- The integration sends no telemetry.

## License

[MIT](LICENSE)
