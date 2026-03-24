from google_auth_oauthlib.flow import InstalledAppFlow
import pickle
from google_auth_oauthlib.flow import InstalledAppFlow
import pickle

SCOPES = ["https://www.googleapis.com/auth/calendar.events"]

flow = InstalledAppFlow.from_client_secrets_file("credentials.json", SCOPES)
creds = flow.run_local_server(port=0)

with open("token_calendar.pkl", "wb") as f:
    pickle.dump(creds, f)
