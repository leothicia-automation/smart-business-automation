from fastapi import FastAPI
from pydantic import BaseModel, EmailStr, Field

# Crée l'application
app = FastAPI(title="Smart Business Automation")

# Les informations qu'une demande doit contenir
class QuoteRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    message: str = Field(min_length=10, max_length=2000)

# Reçoit une demande envoyée à l'adresse /requests
@app.post("/requests", status_code=201)
def create_request(request: QuoteRequest):
    return {"status": "received", "data": request}