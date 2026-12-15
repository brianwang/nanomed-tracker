"""Start a local-only server. Open http://127.0.0.1:8501."""
import uvicorn
if __name__ == '__main__':
    uvicorn.run('nanomed.app:app', host='127.0.0.1', port=8501)
