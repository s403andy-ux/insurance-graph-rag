# -*- coding: utf-8 -*-
"""
Created on Fri Nov 28 10:33:06 2025

@author: s403a
"""

import re
import json

# ========== FIXED SCHEMA ==========
NODE_TYPES = [
    "Case", "Diagnosis", "Treatment", "ClaimAmount",
    "Issue", "DecisionOutcome", "LegalArticle",
    "ContractClause", "CourtPrecedent"
]

RELATIONS = {
    "Diagnosis": "HAS_DIAGNOSIS",
    "Treatment": "HAS_TREATMENT",
    "ClaimAmount": "CLAIM_AMOUNT",
    "Issue": "HAS_ISSUE",
    "DecisionOutcome": "OUTCOME",
    "LegalArticle": "CITES_LAW",
    "ContractClause": "CITES_CLAUSE",
    "CourtPrecedent": "REFERENCE_CASE"
}


# ========== PARSER ==========
def parse_summary(text):

    def extract(pattern):
        match = re.search(pattern, text, re.S)
        return match.group(1).strip() if match else None

    return {
        "case_id": extract(r"評議字號[:：]\s*(.*)"),
        "decision": extract(r"主文[:：]\s*(.*)"),
        "diagnosis": extract(r"病名[:：]\s*(.*)"),
        "treatments": re.findall(r"(手術|治療|切除|海扶刀|腹腔鏡|療程)\S*", text),
        "claim": extract(r"請求標的[:：]\s*(.*?元)"),
        "issue": extract(r"爭點[:：]\s*(.*)"),
        "laws": re.findall(r"(民法.*?條|保險法.*?條|金融消費者保護法.*?條)", text),
        "clauses": re.findall(r"(保單條款.*?條|附約.*?條|第\s*\d+\s*條)", text),
        "precedents": re.findall(r"(判決.*?字第.*?號)", text)
    }


# ========== CONVERT TO GRAPH ==========
def build_kg(data):

    nodes, edges = [], []

    def add_node(node_type, value):
        if value:
            nodes.append({"type": node_type, "name": value})

    # Core Case Node (root)
    case_node = f"Case_{data['case_id']}"
    nodes.append({"type": "Case", "id": case_node})

    # Mapping to Node Types
    add_node("Diagnosis", data["diagnosis"])
    add_node("ClaimAmount", data["claim"])
    add_node("Issue", data["issue"])
    add_node("DecisionOutcome", data["decision"])

    for t in data["treatments"]:     add_node("Treatment", t)
    for l in data["laws"]:           add_node("LegalArticle", l)
    for c in data["clauses"]:        add_node("ContractClause", c)
    for p in data["precedents"]:     add_node("CourtPrecedent", p)

    # Generate Edges
    for n in nodes:
        if n["type"] != "Case":
            edges.append({
                "from": case_node,
                "to": n.get("id", n.get("name")),
                "relation": RELATIONS.get(n["type"], "RELATED")
            })

    return nodes, edges


# ========== FILE EXPORT ==========
def export(nodes, edges, prefix="output"):

    with open(f"{prefix}_nodes.json", "w", encoding="utf-8") as f:
        json.dump(nodes, f, ensure_ascii=False, indent=2)

    with open(f"{prefix}_edges.json", "w", encoding="utf-8") as f:
        json.dump(edges, f, ensure_ascii=False, indent=2)

    # Neo4j Cypher Export
    with open(f"{prefix}.cypher", "w", encoding="utf-8") as f:
        for n in nodes:
            if n["type"] == "Case":
                f.write(f"MERGE (c:Case {{id:'{n['id']}'}});\n")
            else:
                f.write(f"MERGE (n:{n['type']} {{name:'{n['name']}'}});\n")

        for e in edges:
            f.write(f"MATCH (a:Case {{id:'{e['from']}'}}),(b {{name:'{e['to']}'}})\n"
                    f"MERGE (a)-[:{e['relation']}]->(b);\n")


# ========== RUN DEMO ==========
if __name__ == "__main__":
    raw = open("sample.txt", encoding="utf-8").read()   # <--- 你摘要丟進來
    data = parse_summary(raw)
    nodes, edges = build_kg(data)
    export(nodes, edges)

    print("✅ Nodes/Edges generated successfully")
