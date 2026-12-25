# Webhouse server API: where firmware and CAN profiles live

The three Android apps are thin BLE front-ends over a shared **Webhouse** telematics backend
(product brands **SWAT Tracking** / **GridTraq**). Firmware images and vehicle CAN profiles are **not**
bundled in any APK — they are fetched from this server behind a logged-in dealer/installer account. This
document maps that gate from a first-hand decompile of `WebhouseStandard` (the shared server client in the
installer and dealer assemblies). **It records mechanism, host names and endpoint paths only — no tokens,
passwords, device identifiers, account data or any other secret or personal value is reproduced here.**

This is the server-side frontier noted elsewhere as "firmware/CAN are server-side": the apps cannot reach
firmware or CAN profiles without valid account credentials for one of these hosts, so no amount of
bench-hardware or app-only work unlocks them. Documented so the gate is precisely understood.

## 1. Hosts

`Webhouse.Settings.Security.Dom` returns a base URL switched by a `location` enum (USA / Australia / Test):

| Location | Base host |
|---|---|
| USA | `https://api.swattracking.com` |
| Australia | `https://devapi.gridtraqcentral.com` |
| Test | a hardcoded developer LAN host (private `192.168.x.x` IP; the vendor's own test server, not reachable externally) |

## 2. Authentication

- `Security.PostLogin(username, password, appstring)` POSTs credentials; the JSON response's `UserToken`
  field is stored as `Security.AuthTokenInstaller` or `AuthTokenDealer` (which one depends on the app).
- Every subsequent request carries that token in a **`Token-User`** HTTP header, plus a **`csUserAgent`**
  header of the form `appstring|deviceModel|osVersion|deviceId|…`. (The device-identifying values in that
  header are exactly the kind of data we never reproduce; only the header's existence is noted.)
- A separate `GetAuthenticateUser(email, authcode, …)` hits `/api/users/dev/002/authenticateregistration`
  for registration confirmation.

So the gate is an ordinary account login: valid dealer/installer credentials → a `UserToken` → authorised
API access. No universal key or bundled credential exists in the client.

## 3. Request mechanism

`Web.GetRequest(apiLocation, parameters, appstring)` issues `HttpClient` GETs to `Dom + apiLocation +
parameters` with the `Token-User`/`csUserAgent` headers; POSTs send `application/json`. Responses are JSON,
deserialised into `Response*` DTOs.

## 4. Endpoints observed (all under `/api/…`, with a `/dev/00N/` version segment)

| Area | Path(s) | Purpose |
|---|---|---|
| Users | `/api/users/dev/002/authenticateregistration` | registration confirm |
| Accounts | `/api/accounts/dev/002/getaccount`, `/getaccountslisttype`, `/dev/001/createaccount`, `/saveverificationcode` | account management |
| **CAN profiles** | `/api/vehiclecansupport/dev/002/filter?…filter=make:<m>\|model:<m>\|supported:true`, `/api/vehiclecansupport/dev/002/getallfiles` | **list / fetch the vehicle CAN profile** (`VehicleCANInformation` + `ResponseVehicleCANFile.BinaryFile`), selected by make/model |
| Fitments | `/api/fitments/dev/00N/{new,newdirecttoaccount,repair,swop,removal,validaterepair,validateserial}` | install/repair/transfer records |
| Control room | `/api/controlroom/dev/001/addalarmevent?serialno=…&alarmcode=…` | push an alarm event |
| Firmware | `Firmware.GetFirmwareFile(appstring)` → `FirmwareFile.File` is **Base64** decoded into `AppSettings.FirmwareFile` (cached locally as `firmware<n>.<appstring>`) | firmware image, server-fetched; the exact download endpoint was not pinned in this pass |

## 5. What this means for the research frontier

- **CAN profiles** are per-vehicle config fetched from `/api/vehiclecansupport/…` by make/model, gated by a
  logged-in account. The on-device file is AES-decrypted client-side with the already-recovered scheme
  (see `OPERATION_COVERAGE.md`); obtaining a *new* profile needs account access to one of the hosts above.
- **Firmware** is a Base64 image delivered by the same backend; same account gate.
- Neither is a protocol/app gap — both are server-gated. This closes "can we find firmware / CAN profiles
  in the apps?" with the precise answer: **no (not bundled); they come from the Webhouse account API above,
  which needs dealer/installer credentials.**

## 6. Deliberately not reproduced

No `UserToken`/`Token-User` value, no username/password, no `csUserAgent` device identifiers, no account or
serial data, and no recovered key bytes. Mechanism, host names and endpoint paths only — enough to
understand the gate, nothing that is a credential or personal datum.
