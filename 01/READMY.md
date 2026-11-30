How to Run

### Clone the repository:
    git clone <your-repo-url>
    cd 01

### Set up Environment Variables
MAGIC_HOUR_API_KEY=your_api_key_here

### Start the Docker containers:

docker compose up --build
The backend will be available at http://localhost:9696.
Frontend not connected (yet)

### API Endpoints
POST /generate-hw1-magic

Generates 10 images in a single run using the z-image-turbo model, measures the generation time for each, and calculates the projected cost for scaling to 1,000 assets.

Payload: { "prompt": '' } 

Response: JSON containing generation times, median time, local image URLs, and the projected cost.
