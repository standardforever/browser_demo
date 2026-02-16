import openai
import json
import os

# Set your API Key
os.environ["OPENAI_API_KEY"] = ""
client = openai.OpenAI()

RULES_FILE = "transformation_rules.txt"

def load_rules():
    """Reads the current rules from the text file."""
    if not os.path.exists(RULES_FILE):
        return "No rules found."
    with open(RULES_FILE, "r") as f:
        return f.read()

def save_rules(new_content):
    """Overwrites the text file with updated rules."""
    with open(RULES_FILE, "w") as f:
        f.write(new_content)
    print("\n[SYSTEM] Rules file has been updated successfully.")

def ai_agent_process(user_input):
    current_rules = load_rules()

    system_prompt = f"""
    You are an AI Transformation Agent for Odoo ERP.
    
    SOURCE OF TRUTH (CURRENT RULES):
    {current_rules}

    YOUR TASKS:
    1. DATA TRANSFORMATION: If the user provides CRM data, generate a JSON payload for Odoo.
    2. RULE MANAGEMENT: If the user asks to add, edit, or delete a rule:
       - Update the 'SOURCE OF TRUTH' text.
       - Ensure NO DUPLICATES.
       - If a customer name changes, update it in all tables.
    
    OUTPUT FORMAT:
    You must return a valid JSON object only.
    - If updating rules: {{"action": "update", "new_rules": "FULL_UPDATED_TEXT_HERE"}}
    - If transforming data: {{"action": "transform", "erp_payload": {{...}}, "post_processing_steps": "..."}}
    """

    response = client.chat.completions.create(
        model="gpt-4o", # Or gpt-3.5-turbo
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_input}
        ],
        response_format={ "type": "json_object" }
    )

    result = json.loads(response.choices[0].message.content)

    if result["action"] == "update":
        save_rules(result["new_rules"])
        print("Updated Content Preview:\n", result["new_rules"][:200] + "...")
    
    elif result["action"] == "transform":
        print("\n--- GENERATED ERP PAYLOAD ---")
        print(json.dumps(result["erp_payload"], indent=2))
        print("\n--- REQUIRED ODOO STEPS ---")
        print(result["post_processing_steps"])

# --- EXAMPLES OF USE ---

# Example A: Transforming CRM Data
print("Task 1: Transforming CRM Lead to Invoice...")
crm_data = "Lead Name: ACME Trading Corporation Limited, ID: CRM_995, Total: 1500.00, Date: 2024-11-01, InvoiceID: INV088"
ai_agent_process(crm_data)

# Example B: Updating a Rule (Adding a new customer)
print("\nTask 2: Updating rules...")
update_request = "Add a new customer 'Global Tech Solutions' from Germany. They have 0% tax, 45 day terms, and use 'Wire Transfer' as payment method. Add them to the name mapping as 'Global Tech ERP'."
ai_agent_process(update_request)

# Example C: Deleting a Rule
print("\nTask 3: Deleting a rule...")
delete_request = "Remove Echo IT Services from all mapping rules."
ai_agent_process(delete_request)