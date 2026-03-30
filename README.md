# Local Video Eraser

This project is a local video magic eraser application that allows you to easily remove objects from videos utilizing offline AI models. It consists of a FastApi Python backend and a Next.js front-end. 

## Requirements
- Python 3.10+
- Node.js & npm
- A compatible GPU is highly recommended for running the AI models (SAM2 and ProPainter).

## Project Structure

- `backend/`: The FastAPI backend serving SAM2 and ProPainter models.
- `webapp/`: The Next.js web frontend.
- `config.yaml`: Configuration file for video processing limits.

---

## Configuration

The application uses a `config.yaml` file in the root directory to control video processing constraints. You can modify this file to adjust the maximum resolution and duration:

```yaml
max_resolution: 480 # Maximum height resolution (e.g. 480 for 480p)
max_length: 2       # Maximum length of output video in seconds
```

---

## How to Run

You will need to run both the frontend and the backend simultaneously in two separate terminal windows.

### 1. Start the Backend

The backend utilizes Python and FastAPI to provide endpoints for the SAM2 and ProPainter models.

```bash
# Navigate to the backend directory
cd backend

# (Optional but recommended) Create and activate a virtual environment
python -m venv venv
source venv/bin/activate  # On Windows use: venv\Scripts\activate

# Install the dependencies
pip install -r requirements.txt

# Start the FastAPI server
python app.py
```
The backend API will run on `http://localhost:8000`. 

### 2. Start the Frontend

The front end is built with Next.js.

```bash
# Navigate to the webapp directory
cd webapp

# Install the Node.js dependencies
npm install

# Start the development server
npm run dev
```

The web app will run on `http://localhost:3000`. Open this URL in your web browser to use the application.
