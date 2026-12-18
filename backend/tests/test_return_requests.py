"""Submitting return requests and uploading photos (spec tests 13-18).

Storage is replaced by an in-memory fake, so no files reach Supabase. Everything
else is real: the rules, the database and the ownership checks.
"""

import io
import uuid

import pytest
from PIL import Image

from app import storage
from app.routers import returns as return_routes
from tests.helpers import login
from tests.test_order_tracking import DELIVERY_STEPS, move
from tests.test_orders import order_body, shopper  # noqa: F401 (fixture)
from tests.test_return_eligibility import delivered  # noqa: F401 (fixture)

def make_image(fmt: str, size=(8, 8), **options) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, (200, 30, 30)).save(out, fmt, **options)
    return out.getvalue()


PNG = make_image("PNG")
JPEG = make_image("JPEG")
WEBP = make_image("WEBP")

SIZE_ANSWERS = {"size_ordered": "UK 9", "fit_issue": "Too small", "used": "no", "tags_attached": "yes"}
DAMAGE_ANSWERS = {
    "damaged_on_delivery": "yes", "problem_details": "Cracked lid", "still_usable": "no",
    "original_packaging": "yes", "accessories_complete": "yes",
}


class FakeStorage:
    def __init__(self):
        self.files: dict[str, tuple[bytes, str]] = {}
        self.down = False

    def check(self):
        if self.down:
            raise storage.StorageError("Photo storage is unavailable. Please try again shortly.")

    def upload(self, path, data, content_type):
        self.check()
        assert path not in self.files
        self.files[path] = (data, content_type)

    def signed_urls(self, paths):
        self.check()
        return {p: f"https://storage.test/sign/{p}?token=t" for p in paths if p in self.files}

    def remove(self, paths):
        self.check()
        for path in paths:
            self.files.pop(path, None)


@pytest.fixture
def fake_storage(monkeypatch):
    fake = FakeStorage()
    for name in ("upload", "signed_urls", "remove"):
        monkeypatch.setattr(storage, name, getattr(fake, name))
    return_routes.uploads.reset()
    return_routes.submissions.reset()
    return fake


@pytest.fixture
def item(delivered, fake_storage):  # noqa: F811
    """The delivered order's only item (2 Zyxtest Kettles, returnable for 7 days)."""
    return delivered["items"][0]


def upload(client, item, data=PNG, content_type="image/png"):
    return client.post(
        f"/api/returns/evidence?order_item_id={item['id']}",
        content=data, headers={"Content-Type": content_type},
    )


def submit(client, item, **changes):
    body = {
        "idempotency_key": str(uuid.uuid4()),
        "order_item_id": item["id"],
        "quantity": 1,
        "reason": "size_fit",
        "answers": SIZE_ANSWERS,
        "resolution": "refund",
    } | changes
    return client.post("/api/returns", json=body)


def problem_codes(response):
    return [p["code"] for p in response.json()["detail"]["problems"]]


def test_size_return_is_submitted_for_review(client, item, delivered):  # noqa: F811
    response = submit(client, item, quantity=2, comments="  Half a size small  ")
    assert response.status_code == 201, response.text
    ret = response.json()
    assert ret["return_ref"].startswith("RET-") and ret["status"] == "pending_review"
    assert (ret["order_ref"], ret["reason"], ret["resolution"]) == (delivered["order_ref"], "size_fit", "refund")
    # Worked out from the order's own price, delivery not included.
    assert ret["refund_amount"] == 39.98 and ret["items"][0]["quantity"] == 2
    assert ret["comments"] == "Half a size small"
    assert ret["answers"][1] == {"id": "fit_issue", "question": "What is the problem with the fit?", "answer": "Too small"}
    assert ret["eligibility_summary"].startswith("You can return this item until")
    assert [(h["from_status"], h["to_status"]) for h in ret["history"]] == [(None, "pending_review")]

    assert [r["id"] for r in client.get("/api/returns").json()] == [ret["id"]]
    assert client.get(f"/api/returns/{ret['id']}").json() == ret
    # Both kettles are now in an open request.
    eligibility = client.get(f"/api/orders/{delivered['id']}/return-eligibility").json()
    assert eligibility["items"][0]["problems"][0]["code"] == "return_in_progress"


def test_damaged_return_needs_a_photo(client, item, fake_storage):
    response = submit(client, item, reason="damaged", answers=DAMAGE_ANSWERS)
    assert response.status_code == 409
    assert problem_codes(response) == ["evidence_required"]
    assert client.get("/api/returns").json() == []


def test_damaged_return_with_photos(client, item, fake_storage):
    first, second = upload(client, item), upload(client, item, WEBP, "image/webp")
    assert (first.status_code, second.status_code) == (201, 201), first.text
    photo = first.json()
    assert photo["content_type"] == "image/png" and photo["url"].startswith("https://storage.test/sign/")
    assert [p["id"] for p in client.get(f"/api/returns/evidence?order_item_id={item['id']}").json()] == [
        photo["id"], second.json()["id"],
    ]

    response = submit(
        client, item, reason="damaged", answers=DAMAGE_ANSWERS, resolution="replacement",
        evidence_ids=[photo["id"], second.json()["id"]],
    )
    assert response.status_code == 201, response.text
    ret = response.json()
    assert len(ret["evidence"]) == 2 and ret["refund_amount"] == 0
    # The photos now belong to the request: no longer drafts, and can't be removed.
    assert client.get(f"/api/returns/evidence?order_item_id={item['id']}").json() == []
    assert client.delete(f"/api/returns/evidence/{photo['id']}").status_code == 404
    assert len(fake_storage.files) == 2


def test_wrong_item_return(client, item, fake_storage):
    photo = upload(client, item, JPEG, "image/jpeg").json()
    answers = {"received_instead": "A blue toaster", "original_packaging": "no"}
    response = submit(client, item, reason="wrong_item", answers=answers, evidence_ids=[photo["id"]])
    assert response.status_code == 201, response.text
    assert [a["answer"] for a in response.json()["answers"]] == ["A blue toaster", "no"]


def test_follow_up_questions_must_be_answered(client, item):
    response = submit(client, item, answers={"size_ordered": "UK 9", "used": "perhaps"})
    assert response.status_code == 409
    assert problem_codes(response) == ["answer_required", "invalid_answer", "answer_required"]


def test_repeated_submission_returns_the_same_request(client, item):
    key = str(uuid.uuid4())
    first = submit(client, item, idempotency_key=key, quantity=2)
    again = submit(client, item, idempotency_key=key, quantity=2)
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json()["id"] == first.json()["id"]

    # A new request for the same items is refused while the first is open.
    duplicate = submit(client, item, quantity=1)
    assert duplicate.status_code == 409 and problem_codes(duplicate) == ["return_in_progress"]
    assert len(client.get("/api/returns").json()) == 1


def test_part_of_an_item_can_be_returned_then_the_rest(client, item):
    assert submit(client, item, quantity=1).status_code == 201
    too_many = submit(client, item, quantity=2)
    assert problem_codes(too_many) == ["invalid_quantity"]
    assert submit(client, item, quantity=1).status_code == 201


def test_upload_checks_the_real_file_type_and_size(client, item, fake_storage):
    # A text file that claims to be a PNG is refused: the bytes decide.
    assert upload(client, item, b"<html>not an image</html>", "image/png").status_code == 415
    assert upload(client, item, b"GIF89a" + b"\x00" * 20, "image/gif").status_code == 415
    assert upload(client, item, b"").status_code == 422
    # A real header with nothing behind it isn't a readable image.
    assert upload(client, item, b"\x89PNG\r\n\x1a\n" + b"\x00" * 64).status_code == 415
    big = PNG + b"\x00" * (5 * 1024 * 1024)
    assert upload(client, item, big).status_code == 413
    assert fake_storage.files == {}


def test_at_most_three_photos_per_item(client, item, fake_storage):
    photos = [upload(client, item).json() for _ in range(3)]
    fourth = upload(client, item)
    assert fourth.status_code == 409 and fourth.json()["detail"]["code"] == "too_many_images"

    # Removing one frees a place, and deletes the file too.
    assert client.delete(f"/api/returns/evidence/{photos[0]['id']}").status_code == 204
    assert len(fake_storage.files) == 2
    assert upload(client, item).status_code == 201
    assert client.delete(f"/api/returns/evidence/{photos[0]['id']}").status_code == 404


def test_photos_only_for_returnable_items(client, admin, shopper, product, fake_storage):  # noqa: F811
    order = client.post("/api/orders", json=order_body(product)).json()
    undelivered = order["items"][0]
    response = upload(client, undelivered)
    assert response.status_code == 409 and response.json()["detail"]["code"] == "not_eligible"
    assert problem_codes(submit(client, undelivered)) == ["not_delivered"]


def test_expired_window_is_refused_on_submit(client, connection, item, delivered):  # noqa: F811
    connection.execute(
        "update orders set delivered_at = now() - interval '8 days' where id = %s", [delivered["id"]]
    )
    assert problem_codes(submit(client, item)) == ["window_closed"]


def test_other_customers_see_nothing(client, supabase, item, fake_storage):
    photo = upload(client, item).json()
    ret = submit(client, item).json()

    supabase.add("zyx-other@test.invalid")
    login(client, "zyx-other@test.invalid")
    assert upload(client, item).status_code == 404
    assert client.get(f"/api/returns/evidence?order_item_id={item['id']}").json() == []
    assert client.delete(f"/api/returns/evidence/{photo['id']}").status_code == 404
    assert client.get(f"/api/returns/{ret['id']}").status_code == 404
    assert client.get("/api/returns").json() == []
    assert submit(client, item).status_code == 404
    assert len(fake_storage.files) == 1


def test_storage_outage_saves_nothing(client, item, fake_storage):
    fake_storage.down = True
    response = upload(client, item)
    assert response.status_code == 503
    assert response.json()["detail"] == "Photo storage is unavailable. Please try again shortly."
    fake_storage.down = False
    assert client.get(f"/api/returns/evidence?order_item_id={item['id']}").json() == []


def test_signed_out_visitors_are_refused(client, supabase, fake_storage):
    some_id = uuid.uuid4()
    assert client.post(f"/api/returns/evidence?order_item_id={some_id}", content=PNG).status_code == 401
    assert client.get("/api/returns").status_code == 401
    assert client.get(f"/api/returns/{some_id}").status_code == 401
    assert submit(client, {"id": str(some_id)}).status_code == 401


def test_policy_lists_follow_up_questions(client):
    questions = client.get("/api/returns/policy").json()["questions"]
    assert [q["id"] for q in questions["size_fit"]] == list(SIZE_ANSWERS)
    assert questions["size_fit"][1]["options"][0] == "Too small"
    assert questions["other"] == []


def test_returns_are_listed_newest_first(client, connection, admin, shopper, product, fake_storage):  # noqa: F811
    refs = []
    for _ in range(2):
        order = client.post("/api/orders", json=order_body(product)).json()
        for step in DELIVERY_STEPS:
            move(client, admin, order, step)
        ret = submit(client, order["items"][0]).json()
        # One transaction never moves now() on, so age the first one by hand.
        connection.execute(
            "update return_requests set created_at = created_at - interval '1 hour' where id <> %s"
            " and user_id = (select user_id from return_requests where id = %s)",
            [ret["id"], ret["id"]],
        )
        refs.append(ret["return_ref"])
    assert [r["return_ref"] for r in client.get("/api/returns").json()] == refs[::-1]


def test_photos_are_stored_without_hidden_data(client, item, fake_storage):
    # A phone photo with its location in the EXIF data, and a picture with a web
    # page appended to it: only clean picture data is kept.
    exif = Image.Exif()
    exif[0x010F] = "PhoneMaker"  # Camera make
    exif[0x8825] = {2: (12.0, 58.0, 0.0), 4: (77.0, 35.0, 0.0)}  # GPS latitude and longitude
    with_location = make_image("JPEG", exif=exif.tobytes())
    assert b"PhoneMaker" in with_location
    disguised = PNG + b"<script>alert(1)</script>"

    for data in (with_location, disguised):
        assert upload(client, item, data).status_code == 201
    stored = [data for data, _ in fake_storage.files.values()]
    assert not any(b"PhoneMaker" in d or b"<script>" in d for d in stored)
    assert {Image.open(io.BytesIO(d)).format for d in stored} == {"JPEG", "PNG"}
    assert all(not Image.open(io.BytesIO(d)).getexif() for d in stored)


def test_huge_pictures_are_refused(client, item, fake_storage, monkeypatch):
    # A small file that would unpack into an enormous picture.
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 1000)
    assert upload(client, item, make_image("PNG", size=(100, 100))).status_code == 415
    assert fake_storage.files == {}
