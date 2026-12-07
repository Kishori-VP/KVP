from datetime import timedelta

from bson import ObjectId

from app.utils.dates import utcnow

API = "/api/v1"


def ok(response, code=200):
    assert response.status_code == code, f"{response.status_code}: {response.text}"
    return response.json()


def test_volunteer_notifications_older_than_two_weeks_are_hidden(client, admin, mongo):
    phone = "9000000999"
    volunteer = ok(client.post(f"{API}/users", headers=admin, json={
        "name": "Notification Volunteer", "phone": phone, "password": "volunteer-notifications",
        "role": "volunteer",
    }), 201)
    token = ok(client.post(f"{API}/auth/login", json={
        "identifier": phone, "password": "volunteer-notifications",
    }))["access_token"]
    volunteer_headers = {"Authorization": f"Bearer {token}"}

    now = utcnow()
    volunteer_id = ObjectId(volunteer["id"])
    admin_id = mongo.users.find_one({"phone": "9000000001"})["_id"]
    mongo.notifications.insert_many([
        {"user_id": volunteer_id, "type": "test", "title": "Expired volunteer alert",
         "is_read": False, "created_at": now - timedelta(days=15)},
        {"user_id": volunteer_id, "type": "test", "title": "Recent volunteer alert",
         "is_read": False, "created_at": now - timedelta(days=13)},
        {"user_id": admin_id, "type": "test", "title": "Older admin alert",
         "is_read": False, "created_at": now - timedelta(days=15)},
    ])

    volunteer_list = ok(client.get(f"{API}/notifications", headers=volunteer_headers))
    volunteer_titles = {item["title"] for item in volunteer_list["items"]}
    assert "Expired volunteer alert" not in volunteer_titles
    assert "Recent volunteer alert" in volunteer_titles
    assert ok(client.get(f"{API}/notifications/unread-count", headers=volunteer_headers))["unread"] == volunteer_list["unread"]

    admin_list = ok(client.get(f"{API}/notifications", headers=admin, params={"page_size": 500}))
    assert "Older admin alert" in {item["title"] for item in admin_list["items"]}
