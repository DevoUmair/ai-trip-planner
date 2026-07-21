from main import app
from fastapi.testclient import TestClient

client = TestClient(app)
response = client.post('/query', json={'query': 'plan a 5 days trip to sri lanka'})
print(response.status_code)
print(response.text)
