from flask import Blueprint, render_template, request, current_app

bp = Blueprint("main", __name__)

@bp.route("/", methods=["GET"])
def index():
    query = request.args.get("q", "")
    results = []

    if query:
        body = {
            "query": {
                "multi_match": {
                    "query": query,
                    "fields": ["content", "filename", "customer_name", "beneficiary_name", "petition_no", "category"]
                }
            },
            "size": 50
        }

        resp = current_app.opensearch.search(
            index="documents",
            body=body
        )

        for hit in resp["hits"]["hits"]:
            source = hit["_source"]
            results.append(source)

    return render_template("index.html", results=results, query=query)
