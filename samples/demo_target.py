"""Tiny local service for demonstrating TestGenius API status checks."""

from flask import Flask, jsonify


app = Flask(__name__)


@app.get("/health")
def health():
    return jsonify(status="ok"), 200


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5001)
