"""Small optional offline probabilistic model. All texts are synthetic."""
from collections import Counter, defaultdict
import math
import re

TRAIN = (
    ("LATENCY", "gateway request latency high"),
    ("LATENCY", "response duration latency rising"),
    ("LATENCY", "request response time slow"),
    ("LATENCY", "yanıt gecikmesi arttı"),
    ("CPU", "processor utilization high"),
    ("CPU", "CPU load saturated"),
    ("CPU", "processor CPU usage elevated"),
    ("CPU", "işlemci yükü arttı"),
    ("ERROR_RATE", "error rate rising failures"),
    ("ERROR_RATE", "many requests failed with error"),
    ("ERROR_RATE", "failure rate over error threshold"),
    ("ERROR_RATE", "hata oranı yükseldi"),
)
HELD_OUT = (
    ("LATENCY", "gateway response latency increased"),
    ("LATENCY", "yüksek gecikmesi olan yanıt"),
    ("CPU", "worker processor utilization climbed"),
    ("CPU", "CPU usage above target"),
    ("ERROR_RATE", "new failures raised error rate"),
    ("ERROR_RATE", "serviste hata oranı arttı"),
)
READ_ONLY = {
    "LATENCY": "Benzer isteklerin yanıt sürelerini, kanıt zamanlarıyla karşılaştır.",
    "CPU": "Kanıt zamanlarına ait işlemci kullanım ölçümlerini incele.",
    "ERROR_RATE": "Kanıt zamanlarına ait hata oranı ve istek sayısını karşılaştır.",
}

def tokens(text):
    return re.findall(r"[^\W\d_]+", text.casefold(), flags=re.UNICODE)

class Classifier:
    def __init__(self, rows=TRAIN):
        self.labels = Counter()
        self.word_counts = defaultdict(Counter)
        self.vocabulary = set()
        for label, text in rows:
            terms = tokens(text)
            self.labels[label] += 1
            self.word_counts[label].update(terms)
            self.vocabulary.update(terms)
        self.word_totals = {label: sum(counts.values()) for label, counts in self.word_counts.items()}

    def classify(self, message):
        terms = [t for t in tokens(message) if t in self.vocabulary]
        if len(set(terms)) < 2:
            return {"label": None, "known_terms": sorted(set(terms)), "status": "insufficient_vocabulary"}
        scores = {}
        for label, frequency in self.labels.items():
            counts = self.word_counts[label]
            total = self.word_totals[label] + len(self.vocabulary)
            scores[label] = math.log(frequency / sum(self.labels.values())) + sum(
                math.log((counts[t] + 1) / total) for t in terms)
        winner = sorted(scores, key=lambda k: (-scores[k], k))
        gap = scores[winner[0]] - scores[winner[1]] if len(winner) > 1 else 0
        if gap < math.log(2):
            return {"label": None, "known_terms": sorted(set(terms)), "status": "ambiguous"}
        return {"label": winner[0], "known_terms": sorted(set(terms)), "status": "classified"}

def add_model_hints(report):
    """Model output is advisory; evidence, identity, severity and ranking stay intact."""
    model = Classifier()
    for event in report["incidents"]:
        hint = model.classify(" ".join(row["message"] for row in event["evidence"]))
        if hint["label"]:
            hint["suggested_review"] = READ_ONLY[hint["label"]]
        event["model_hint"] = hint
    return report
