"""Run the development server:  python run.py"""
from rafeeq import create_app

app = create_app()

if __name__ == "__main__":
    app.run(debug=True, port=5000)
