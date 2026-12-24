import json
import statistics
import time
import urllib.request

wrong_answered, wrong_refused, times, errors = [], [], [], 0

with open("eval_answers.txt", "w") as log:
    for case in json.load(open("evals.json")):
        request = urllib.request.Request(
            "http://127.0.0.1:8000/ask",
            data=json.dumps({"question": case["q"]}).encode(),
            headers={"Content-Type": "application/json"},
        )
        answer, first, start = "", None, time.perf_counter()
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                for line in response:
                    if line.startswith(b"data: "):
                        first = first or time.perf_counter() - start
                        answer += json.loads(line[6:])["text"]
        except Exception as error:
            answer = f"ERROR: {error}"

        log.write(f"Q: {case['q']}\nA: {answer}\n\n")
        if answer.startswith("ERROR") or "service is busy" in answer:
            errors += 1
        else:
            times.append(first)
            text = answer.lower()
            refused = "not found in your documents" in text or "couldn't find" in text
            if case["file"] is None and not refused:
                wrong_answered.append(case["q"])
            if case["file"] and refused:
                wrong_refused.append(case["q"])
        print(".", end="", flush=True)
        time.sleep(5)  # go easy on rate limits

print(f"\nErrors: {errors}")
print(f"Answered when it should refuse: {wrong_answered}")
print(f"Refused when it should answer:  {wrong_refused}")
if times:
    print(f"Median time to first text: {statistics.median(times):.1f}s")