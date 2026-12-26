"""Small, inspectable text ML router. Trained only on bundled synthetic phrases."""
from collections import Counter, defaultdict
import math
import re

TRAIN = {
 "CPU": ("cpu utilization rising processor saturated","processor load high cpu busy","cpu usage exceeded threshold","processor cores utilization high","cpu usage elevated during request burst","CPU load saturation sustained"),
 "LATENCY": ("request latency rising response duration slow","response time exceeded latency target","gateway response latency above objective","request duration slow response","response time increased latency spike","request latency high during traffic"),
 "QUEUE": ("queue backlog growing depth high","pending jobs queue depth increased","queue backlog accumulated workers","job queue waiting backlog high","queued messages backlog increasing","queue depth exceeds limit pending jobs"),
 "ERROR_RATE": ("request error rate failures rising","failed requests error ratio increased","error rate threshold exceeded","error fraction raised failures","failed operations error rate above target","errors failed request ratio increasing"),
 "TIMEOUT": ("storage operation timeout deadline exceeded","read timeout waiting for response deadline","call timed out request deadline elapsed","storage request timeout raised","operation timed out before deadline","deadline exceeded timed out call"),
}
HOLDOUT = [
 ("CPU","processor cores show elevated utilization"),("CPU","CPU usage keeps rising"),
 ("LATENCY","request response duration increased"),("LATENCY","gateway latency above target"),
 ("QUEUE","pending jobs queue backlog rose"),("QUEUE","queue depth is growing"),
 ("ERROR_RATE","failed requests error ratio climbs"),("ERROR_RATE","request error rate above objective"),
 ("TIMEOUT","storage call timed out"),("TIMEOUT","operation timeout exceeded deadline"),
 (None,"unknown telemetry blorp"),(None,"CPU load and queue backlog"),
]

def tokenize(text): return re.findall(r"[^\W\d_]+",text.casefold(),re.UNICODE)

class Router:
    def __init__(self, training=TRAIN):
        self.docs=Counter(); self.counts=defaultdict(Counter); self.vocab=set()
        for label, phrases in training.items():
            for phrase in phrases:
                words=tokenize(phrase); self.docs[label]+=1
                self.counts[label].update(words); self.vocab.update(words)
        self.total={label:sum(c.values()) for label,c in self.counts.items()}

    def classify(self,text):
        known=set(tokenize(text))&self.vocab
        if len(known)<2:
            return {"label":None,"status":"insufficient_vocabulary","matched_terms":sorted(known),"margin":None}
        scores={label: math.log(self.docs[label]/sum(self.docs.values()))+
                 sum(math.log((self.counts[label][w]+1)/(self.total[label]+len(self.vocab))) for w in known)
                 for label in self.docs}
        ranks=sorted(scores,key=lambda l:(-scores[l],l)); gap=scores[ranks[0]]-scores[ranks[1]]
        # Recognizable mixed topics do not authorize a tool choice.
        strong={l for l in self.docs if sum(self.counts[l][w]>=2 and all(self.counts[k][w]==0 for k in self.docs if k!=l) for w in known)>=2}
        ambiguous=gap<math.log(3) or len(strong)>1
        return {"label":None if ambiguous else ranks[0],"status":"ambiguous" if ambiguous else "classified",
                "matched_terms":sorted(known),"margin":round(gap,3),"alternative":ranks[1]}
