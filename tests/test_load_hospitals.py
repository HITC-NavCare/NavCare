"""load_hospitals: data/hospitals.csv -> one Firestore document per hospital.

 Offline: uses a fake Firestore client.
 """

from app.integrations import load_hospitals


class FakeFirestore:
    """Offline stand-in for the Firestore client: stores set() calls in a dict."""

    def __init__(self):
        self.docs = {}

    def collection(self, name):
        self._collection = name
        return self

    def document(self, doc_id):
        self._key = (self._collection, doc_id)
        return self

    def set(self, data):
        self.docs[self._key] = data


def test_reads_all_120_hospitals_keyed_by_id():
    hospitals = load_hospitals.read_hospitals()

    assert len(hospitals) == 120
    assert all(hospital_id == fields["id"] for hospital_id, fields in hospitals.items())


def test_load_writes_one_hospitals_document_per_hospital():
    fake = FakeFirestore()

    count = load_hospitals.load(fake, load_hospitals.read_hospitals())

    assert count == 120
    assert len(fake.docs) == 120
    assert {collection for collection, _ in fake.docs} == {"hospitals"}


def test_rerun_overwrites_instead_of_duplicating():
    fake = FakeFirestore()
    hospitals = load_hospitals.read_hospitals()

    load_hospitals.load(fake, hospitals)
    load_hospitals.load(fake, hospitals)

    assert len(fake.docs) == 120


def test_converts_one_row(tmp_path):
    path = tmp_path / "hospitals.csv"
    path.write_text(
        "id,name,address,lat,lon,region,pediatric\n"
        "01234567, HÔPITAL A , 1 rue X ,45.5,-73.6,Montréal,\n",
        encoding="utf-8",
    )

    assert load_hospitals.read_hospitals(path) == {
        "01234567": {
            "id": "01234567",  # leading zero kept: ids stay strings
            "name": "HÔPITAL A",  # surrounding spaces trimmed
            "address": "1 rue X",
            "lat": 45.5,  # coordinates become numbers
            "lon": -73.6,
            "region": "Montréal",
            "pediatric": "",  # blank means "unknown" (see README)
        },
    }