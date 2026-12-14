def test_pages_render(client):
    for path in ("/", "/queue", "/dashboard", "/health"):
        assert client.get(path).status_code == 200


def test_parse_endpoint(client):
    data = client.post("/api/parse", json={"text": "laptop broken, urgent"}).get_json()
    assert data["category"] == "it_support" and data["priority"] == "high"


def test_create_and_decide_via_api(client):
    created = client.post("/api/requests", json={"text": "Need access to the SAP finance module"})
    assert created.status_code == 201
    rid = created.get_json()["id"]
    ok = client.post(f"/api/requests/{rid}/transition", json={"status": "approved"})
    assert ok.get_json()["status"] == "approved"
    bad = client.post(f"/api/requests/{rid}/transition", json={"status": "in_review"})
    assert bad.status_code == 409


def test_create_rejects_empty_text(client):
    assert client.post("/api/requests", json={"text": ""}).status_code == 400


def test_form_submission_redirects_to_detail(client):
    resp = client.post("/requests", data={"text": "The AC in meeting room B is not working",
                                          "requester": "Sara"})
    assert resp.status_code == 302 and "/requests/" in resp.headers["Location"]
    assert b"Facilities" in client.get(resp.headers["Location"]).data


def test_metrics(client):
    client.post("/api/requests", json={"text": "Need access to Jira please"})
    m = client.get("/api/metrics").get_json()
    assert m["total"] == 1 and m["open"] == 1
