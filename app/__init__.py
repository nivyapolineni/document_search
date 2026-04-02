from flask import Flask
from opensearchpy import OpenSearch

def create_app():
    app = Flask(__name__)

    app.opensearch = OpenSearch(
        hosts=[{"host": "opensearch", "port": 9200}],
        use_ssl=False,
        verify_certs=False,
        timeout=30
    )

    with app.app_context():
        from . import routes
        app.register_blueprint(routes.bp)

    return app
