# WildlifeSafe Live



Local, persistent tiger monitoring with FastAPI, SQLite, OpenCV and a bundled YOLO-World tiger detector. No sample cameras, accounts or detections are loaded into the live database.



## Windows setup



Open Command Prompt in this folder, or run



~~~bat

cd /d "C:\Users\yende\OneDrive\Documents\Desktop\WildlifeSafe"

python -m pip install -r requirements-ai.txt

start.bat

~~~



Open http://127.0.0.1:8000/ and create the first administrator. Keep the terminal open. Stop an older server with Ctrl+C before starting the updated version.



The AI dependencies can take time and require internet access to install. The base application can also run with `python -m pip install -r requirements.txt`, but camera inference requires the AI dependencies.



## Camera detection and tracking



The bundled models/tiger-world.pt is a pretrained YOLO-World model configured to look for the word “tiger”. It is selected automatically when no custom model is configured. It runs locally after the AI dependencies are installed. The starting confidence threshold is 0.15. This is an uncalibrated model score, and false positives and missed tigers are possible.



1. In Camera network, add a source. Choose **This browser's webcam** for the webcam attached to your computer. Allow camera access when prompted.

2. For an existing server webcam entry, choose **Use browser webcam** on its camera card. RTSP, server webcam and server file sources start automatically when added.

3. Open camera details to see live tiger IDs, bounding boxes and trails. Choose **Track history** to inspect saved positions. Captures appear in the detection review list after a track is confirmed.

4. Edit each camera's role and route in camera details. Use **Choose device** to select a different browser webcam.



Browser webcam monitoring requires an open connected tab on localhost or HTTPS. Server sources run while the application runs. If Windows blocks a webcam, enable camera access in Windows privacy settings and in the browser's site permissions. A preview may remain available when detection is unavailable. Check Settings and validate the model in that case.



To use a custom model, enter the absolute path to a trusted local YOLO .pt file with a class named tiger in Settings, save, and select Validate model. Generic COCO models do not include a tiger class. Validate detection on representative daytime, night and occluded footage before relying on alerts.



The bundled model uses Ultralytics YOLO-World. See https://docs.ultralytics.com/models/yolo-world/ and https://www.ultralytics.com/license for model documentation and licensing. The public-domain tiger photograph in tests/fixtures is used only for validation and never inserted into the live database.



## Reference image, GPS and notifications

The supplied tiger image is stored at data/reference/tiger.png. Settings lets administrators replace it. Observation captures can receive a cosine similarity score calculated locally in the background with the cached CLIP image encoder. Emergency captures prioritize immediate warning and omit this score. The score compares visual features of the crop with the reference and cannot identify an individual tiger. The optional minimum reference similarity setting filters observation candidates before capture. Outside cameras bypass this filter. Zero disables filtering, which is the default. Validate any threshold on representative positive and negative footage first.

Add browser webcams, server webcams or RTSP network cameras under Camera network. For RTSP, enter the camera's stream URL and credentials if required. The server needs network access to the camera. Browser webcams require permission and an open connected tab. This software connects to compatible hardware and does not supply a physical camera.


Camera alerts are stored in Notifications with per-operator read status. Enable browser notifications from the account menu to receive new capture notifications while the dashboard is open. Public warnings still require authority approval. Camera and sighting Delete actions archive records from the active workspace and retain historical evidence and audit records. Operators can edit sightings, and reporters can edit or archive their own pending reports.

## Interactive map and alert management

Camera coordinates can be entered manually or filled using device GPS with permission. Map markers represent registered cameras, verified sightings and incidents. A single uncalibrated camera cannot determine a tiger's exact GPS coordinates. Track paths are image coordinates.

Open Geographic map to pan, zoom, fit markers and select a location. Authorized operators can edit camera and unlinked manual sighting coordinates. Enable real map tiles to display OpenStreetMap. This sends the viewed map area to the tile provider. Editing a manual sighting location returns it to New for review.

Detection log lets operators edit notes or archive records. Camera roles are assigned to cameras. The original model score and captured image are retained. Notifications supports personal notes, read status and removal from the operator's own list.

Use Arm emergency sound in the dashboard header. Test sound plays a sample. The browser must allow audio and the dashboard must remain open. Only outside-camera detections trigger the emergency siren. Browser notifications can also be enabled from the account menu. These alerts do not provide an independent hardware siren or guaranteed background delivery.

## Home and outside cameras

### Public warnings after acknowledgment

An operator selects Acknowledge & warn on an outside camera emergency. This
stops that alert's siren and publishes one public warning. Set the general
Public warning area in Camera details when editing the source. If it is blank,
the warning uses “the monitored area.” The public page is available at
`/public-warnings` on the server and refreshes every ten seconds. Warnings
expire after one hour. Expiry does not confirm that the area is safe. Signed-in
users also see the warning in Notifications and Warnings.

Camera network also supports Forest Entrance, Village Border, Forest Checkpost,
Residential Area and Highway Crossing location types. Forest Entrance cameras
track and capture a tiger after three consecutive detections and send a location
notification. The gate status is entered by an operator and saved with the
observation. The camera does not determine whether the gate is physically open.
The other four types use the outside camera emergency workflow. Notifications
include suggested actions for the location. Operators review the feed and contact
the responsible team.

Existing cameras retain their current behavior until their location type is
changed in Camera network.

In Camera network, edit each camera and choose its role. Give the home camera and its outside cameras the same route name. A route can have one home camera and multiple outside cameras.

* The home camera shows live video only. It does not run tiger detection, save new tiger captures, track animals or trigger alerts.
* Every outside camera triggers an emergency capture and warning on its first tiger prediction. It does not wait for another camera or require a prior home observation.
* The server plays a local Windows siren for up to 30 seconds by default. Acknowledge the emergency in the dashboard to stop it. The server needs an interactive audio output and suitable system volume. Set WS_SERVER_SIREN=0 before starting to disable server audio.
* The dashboard receives emergency events over a live stream and polls as a fallback. Select Arm emergency sound to enable a repeating browser siren until acknowledgement. Browser audio requires a user gesture and an open tab. Test sound from Notifications.
* The geographic map connects recent observations from different cameras on the same route with green dashed lines. The route association window is configurable in Settings and defaults to 30 minutes. The map displays links from the last 24 hours.

Connections are estimates based on camera locations, route name and time. They do not prove that the same tiger appeared at both cameras or show its exact travel path. Markers represent camera locations. A single camera cannot provide the animal's exact GPS position.

Outside cameras bypass the optional reference similarity filter to avoid delaying an emergency. Detector confidence still applies. Validate camera placement, thresholds, false positives and missed detections with representative footage before operational use.

## Train with your own data



Supply trusted local base weights and a labeled YOLO dataset with separate train and validation splits, including a class named `tiger`.



~~~bat

python train_tiger.py --base "C:\Models\base.pt" --data "C:\Datasets\tiger\data.yaml" --epochs 50

~~~



Select the resulting `training_runs/tiger/weights/best.pt` in Settings. Evaluate on an independent test set before deployment.



## Storage and access



The live database is `data/wildlifesafe_live.db`. Captured images are in `data/evidence/`. The old prototype database is retained separately and is never read by the live application. Back up the live database and evidence together. Administrators manage accounts and camera sources. Staff review detections. Authorities approve public warnings and all-clear messages. The interface polls for updates every two seconds.



The optional map tiles use OpenStreetMap and are loaded only after an operator enables them. Tile requests reveal the approximate viewed area to the tile service.



After creating the first administrator, create additional accounts under Users. Each person needs a unique email and password. The available roles are administrator, zoo staff, forest authority and field responder. Public registration is closed. Separate browser profiles or private windows can sign in simultaneously. Tabs in the same browser profile share a session.






## Deployment limits



This is a local prototype. It needs validation on representative tiger footage, real camera sources, secure deployment, backups, access controls, retention policies and operational testing before use in a wildlife emergency. The server binds to localhost by default. For network deployment, configure HTTPS and secure cookies, restrict access, and review the camera credentials and database protection. Do not expose the first-run setup to an untrusted network.



## Tests



~~~bat

python -m unittest discover -s tests -v

~~~



Tests use a temporary database and do not require cameras or model weights.



## Video recordings

Connected cameras automatically record video, including cameras in live view only
mode. Open Recordings to select a camera and play a saved segment. Segments close
about every 60 seconds or when the feed stops. Video is saved at 5 frames per
second without audio, including any overlays shown in the live feed.

Install dependencies with `python -m pip install -r requirements.txt` before
starting the server. The encoder is supplied by imageio-ffmpeg or an installed
ffmpeg executable. Videos are stored under `data/recordings` beside the live
database by default. Set `WS_RECORDINGS_DIR` to use another disk. Videos and
their recording history entries expire 24 hours after the segment starts.
The server checks at startup and every minute. Under Recordings, camera owners
and administrators can clean up recordings older than 30 minutes or all
recordings from the last 24 hours. Cleanup also removes their history entries.
Playback uses the same camera access permissions as the live feed.

## Shared camera network

### Two laptops on the same Wi-Fi

1. On the server laptop, run `ipconfig` and find its Wi-Fi IPv4 address.
2. Run `start-lan.bat` in WildlifeSafe and enter that address. Allow Python
   through Windows Firewall on the private network if Windows asks.
3. Copy only `data/lan-tls/ca.cer` to the other laptop using a trusted method.
   On each Windows laptop, open a terminal in the folder containing that file
   and run `certutil -user -addstore Root ca.cer`. This trusts the local
   WildlifeSafe certificate authority for that Windows user. Keep
   `server-key.pem` on the server laptop.
4. Both laptops open `https://SERVER-IP:8443/` using the server's IPv4 address.
   Sign in with separate WildlifeSafe accounts.
5. On each laptop, open Camera network, add a camera with its own name and
   location, choose This browser webcam, and allow camera access. Leave
   Share live view with all signed-in members selected. Keep both tabs open.
   For an existing camera, open Camera details and select Share with all members.

Both laptops need a network route to the server. Guest Wi-Fi may block devices
from reaching one another. If the server IP changes, run
`python setup_lan.py NEW-IP --replace`, then distribute and trust the new
`ca.cer` on both laptops. Start the server again with the new certificate.

All members must sign in to the same WildlifeSafe server. An administrator sees registered accounts, camera owners, live feeds and emergency events in Camera network and Overview. Members manage their own cameras and can view cameras that other members have explicitly shared. Adding a camera requires consent to share its live feed, location and captures with authorized operators.

Members can add a browser webcam or an RTSP camera. Browser webcams require the member to grant camera access and keep the connected tab open. RTSP submissions wait for an administrator to review the redacted stream address and approve the connection. The server must be able to reach the camera. Administrators can edit or archive cameras and assign the home/outside roles and route names. Use the same route name to connect cameras across members. Camera owners can also manage their own sources.

For multiple devices, localhost on one computer is not the shared server. Provision a certificate trusted by each client for the server hostname, then run:

~~~bat
start-https.bat "C:\Certificates\server.pem" "C:\Certificates\server-key.pem"
~~~

Clients open https://SERVER-HOSTNAME:8443/ and sign in with an account created by the administrator. Restrict firewall access to authorized users. Browser camera access requires trusted HTTPS or localhost.

Live detection, route associations and emergency notifications run on the shared server. Capacity depends on the server hardware and number of streams. Cross-camera links remain estimates. Test camera connectivity, audio and detection on the actual network before operational use.


## Sharing cameras between laptops

1. Run one shared HTTPS server as described above. Both laptops must open the same server address and sign in with their own accounts.
2. Each person opens Camera network and adds their camera with its own location and GPS coordinates. Select “Share live view, camera location and captures with all signed-in members” when adding it.
3. For an existing camera, its owner opens Camera details and selects “Share with all members”, then confirms. Other members can view shared feeds and captures. Only the owner and authorized administrators can manage the source.
4. For browser webcams, allow camera access on the laptop hosting that webcam and keep its connected tab open. The server receives the frames and runs detection. RTSP cameras require administrator approval and network access from the server.

Administrators can remove accounts under Users. Removal ends sessions and archives the account’s cameras. Historical evidence and audit records remain. An administrator cannot remove their own account.

## Predicted location workspace

Open **Predicted location** in the dashboard. Administrators and forest authorities can start a search case, optionally link an active incident, and link existing verified tiger sightings. Staff can review new reports. Only verified reports in the active case affect the estimate. Precise search areas are restricted to authorized staff.

1. Start a case, then add a report by clicking the map or entering coordinates. Reports can include a time, movement direction, description and photograph. The public submission page is at `/prediction-public`.
2. Review the photo flag and verify or reject the report. The local tiger model flags photos for review when its dependencies and weights are available. A flag never verifies a report automatically.
3. The grid updates when verified reports change and every 15 seconds while the workspace is open. Red, orange and yellow show high, medium and low relative scores. The top search areas and confidence are planning estimates. They have not been calibrated as probabilities.
4. Edit the assumed speed and weights. Forest and water increase scores by default. Buildings and villages reduce them. Missing terrain receives no adjustment. The model caps its search radius at 12 km and flags reports older than 24 hours as stale.
5. Enable OpenStreetMap tiles to view the basemap. Administrators can load nearby mapped features from Overpass or import GeoJSON with a `kind` property of forest, water, road, building, village or boundary. Imports replace the current terrain layer. The Overpass request shares a 6 km square around the last verified sighting with that service. Map tiles also share the viewed area with OpenStreetMap. Both actions require confirmation.
6. Review mapped villages and approve a broad public warning. The public page shows a rounded danger zone for one hour. In-app warnings are shown to staff and signed-in members with registered locations inside the broad zone. No SMS or external emergency dispatch is configured.

**Demo** opens an isolated, illustrative three-report sequence. Its reports and terrain never enter the live database or publish warnings.

### PostgreSQL for prediction storage

The existing application continues using its SQLite database for accounts, cameras and incident records. The prediction workspace can use PostgreSQL for its cases, reports, settings and warnings. Without a connection URL it uses the existing SQLite database for those tables.

Install the driver, create a PostgreSQL database and set the connection URL in the terminal that starts WildlifeSafe. For example, in PowerShell, replacing the placeholders with your own credentials:

~~~powershell
python -m pip install -r requirements-prediction.txt
$env:WS_PREDICTION_DATABASE_URL = "postgresql://USER:PASSWORD@HOST:5432/DATABASE"
.\start.bat
~~~

Use a restricted database account and TLS for a remote database. Keep the URL out of source control. The application creates its prediction tables on startup. Changing the URL does not migrate existing prediction records, so back up and migrate them separately if switching storage.

The React and Leaflet browser builds are bundled locally. Their pinned versions and licenses are in `static/map-libs`. To refresh those builds, run `python fetch_map_assets.py` with internet access.

## Sightings and incidents

Camera detections create persistent sightings automatically. Repeated frames for the same tracked event produce one record. Existing detections are imported on startup without sending historical alerts. Manual sightings can include a JPEG or PNG photograph, location, GPS and time. Administrators and forest authorities can review sightings and create linked incidents only after verification, or register an independent incident.

Administrators and forest authorities can update incident status, severity and resolution. Resolve an incident before closing it. Records and timelines remain available.

Notifications are scoped to authorized operators. Open dashboards refresh automatically. Browser sound requires the Arm emergency sound action and an open tab. Camera locations represent the camera, not a tiger's exact position.

The application upgrades the existing SQLite database on startup. Back up the database and evidence folder before deployment, stop the old server with Ctrl+C, and start it again using the existing start script. Uploaded photographs are stored in the database directory under `operation-photos`. The existing camera and recording configuration is retained.
