import json
import os
from openai import OpenAI


ALLOWED_COLUMNS = ["sales_tax_rate", "warehouse_location"]

SCOPE_EXAMPLES = [
    "ADD/CREATE: 'Add a rule for sales_tax_rate where default is 20%'",
    "SPECIFIC OVERRIDE: 'Set the payment_method for customer Yusuf to BACS'",
    "UPDATE: 'Change the delivery_date for Munaray to 14 days'",
    "GET: 'Show me all rules' or 'What is the rule for payment_terms?'",
    "DELETE: 'Remove the override for Yusuf in sales_tax_rate'",
    "MAPPING: 'Map CRM customer ACME to ERP name ACME LTD'"
]





class RuleManager:
    def __init__(self, filename="rules_registry.json"):
        self.filename = filename
        self.rules = self._load_from_disk()

    def _load_from_disk(self):
        if os.path.exists(self.filename):
            with open(self.filename, 'r') as f:
                return json.load(f)
        return {"overall_directives": [], "columns": {}}

    def save(self):
        with open(self.filename, 'w') as f:
            json.dump(self.rules, f, indent=4)

    def get_all(self):
        return self.rules

    def get_specific(self, column_name):
        return self.rules['columns'].get(column_name, "No rules set for this column.")

    def update_rule(self, column_name, default_value, overrides=None):
        if column_name not in self.rules['columns']:
            self.rules['columns'][column_name] = {"default": None, "overrides": {}}
        if default_value is not None:
            self.rules['columns'][column_name]["default"] = default_value
        if overrides:
            self.rules['columns'][column_name]["overrides"].update(overrides)
        self.save()
        return f"✅ Success: Rule for '{column_name}' updated."

    def delete_column(self, column_name):
        if column_name in self.rules['columns']:
            del self.rules['columns'][column_name]
            self.save()
            return f"🗑️ Success: Column '{column_name}' rules deleted."
        return "❌ Error: Column not found."

class RuleAgent:
    def __init__(self, api_key):
        self.client = OpenAI(api_key=api_key)
        self.store = RuleManager()

    def handle_chat(self, user_input):
        system_prompt = f"""
        You are a strict Rule Configuration Assistant.
        
        1. ALLOWED COLUMNS: {ALLOWED_COLUMNS}
        2. SCOPE: You ONLY manage CRM-to-ERP transformation rules (Create, Read, Update, Delete).
        
        GUARDRAILS:
        - If the user mentions a column NOT in the allowed list, set 'status' to 'INVALID_COLUMN'.
        - If the user asks something unrelated to rule management (e.g., weather, general chat, coding), set 'status' to 'OUT_OF_SCOPE'.
        - Otherwise, set 'status' to 'SUCCESS'.

        Current Schema: {json.dumps(self.store.get_all())}

        Respond ONLY with a JSON object:
        {{
            "status": "SUCCESS" | "INVALID_COLUMN" | "OUT_OF_SCOPE",
            "action": "GET_ALL" | "GET_ONE" | "UPDATE" | "DELETE",
            "column_name": "name",
            "params": {{ "default": val, "overrides": {{ "key": "val" }} }},
            "message": "Optional message for the user"
        }}
        """

        response = self.client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_input}
            ],
            response_format={"type": "json_object"}
        )

        res = json.loads(response.choices[0].message.content)
        return self.process_response(res)

    def process_response(self, res):
        status = res.get("status")
        
        if status == "INVALID_COLUMN":
            return f"❌ Error: The column '{res.get('column_name')}' is not recognized. \nAllowed columns are: {', '.join(ALLOWED_COLUMNS)}"
        
        if status == "OUT_OF_SCOPE":
            examples = "\n- ".join(SCOPE_EXAMPLES)
            return f"👋 I'm sorry, I can only help with ERP Rule Management. \n\nYou can ask things like:\n- {examples}"

        # If SUCCESS, execute the logic
        action = res.get("action")
        col = res.get("column_name")
        p = res.get("params", {})

        if action == "GET_ALL":
            return self.store.get_all()
        elif action == "GET_ONE":
            return self.store.get_specific(col)
        elif action == "UPDATE":
            return self.store.update_rule(col, p.get("default"), p.get("overrides"))
        elif action == "DELETE":
            return self.store.delete_column(col)
        
        return "Unknown error occurred."

# --- TESTING ---
if __name__ == "__main__":
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is required to run rules.py directly.")

    agent = RuleAgent(api_key)

    # Test 1: Valid Update
    print("\n--- TEST: Valid Update ---")
    print(agent.handle_chat("Add a rule for sales_tax_rate. customer sam 10percent"))

    # Test 2: Invalid Column
    print("\n--- TEST: Invalid Column ---")
    print(agent.handle_chat("Add a rule for warehouse_location. customer yusuf is London."))

    # Test 3: Out of Scope
    print("\n--- TEST: Out of Scope ---")
    print(agent.handle_chat("What is the best recipe for chocolate cake?"))

    # Test 4: Get All
    print("\n--- TEST: Get All ---")
    print(agent.handle_chat("Show me all the rules."))
