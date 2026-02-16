# nodes/processing/transform_row_node.py

from utils.workflow_graph_state import WorkflowGraphState
from service.llm_client import LLMClient



async def transform_row_node(state: WorkflowGraphState) -> WorkflowGraphState:
    """
    Transform raw spreadsheet row into structured invoice data using LLM
    
    Handles two outcomes:
    1. SUCCESS: Row transformed → proceeds to fill_invoice
    2. FAILURE: Row cannot be transformed → stored in failed_transformations with reason
    
    Failed rows are collected for later notification (text message)
    """
    
    print("\n" + "="*60)
    print("ROW TRANSFORMATION (LLM)")
    print("="*60)
    
    # ============================================
    # FIND SPREADSHEET WORKFLOW
    # ============================================
    
    workflows = state.get("workflows", [])
    spreadsheet_workflow = None
    spreadsheet_index = -1
    
    for idx, wf in enumerate(workflows):
        tab_ref = wf.get("tab_config", {}).get("tab_reference")
        if tab_ref == "spreadsheet_tab" or wf.get("name") == "sharepoint_crm_navigation":
            spreadsheet_workflow = wf
            spreadsheet_index = idx
            
            break
    
    if not spreadsheet_workflow:
        print("  ✗ Spreadsheet workflow not found in state")
        return {
            **state,
            "error_message": "Spreadsheet workflow not found",
            "current_step": "transformation_failed"
        }
    
    
    # ============================================
    # GET CURRENT ROW
    # ============================================
    
    current_row = spreadsheet_workflow.get("current_row")
    current_row_index = spreadsheet_workflow.get("current_row_index", 0)
    rows_failed = spreadsheet_workflow.get("rows_failed", 0)
    failed_transformations = spreadsheet_workflow.get("failed_transformations", [])
    
    if not current_row:
        print("  ✗ No current row to transform")
        
        updated_workflows = workflows.copy()
        updated_workflows[spreadsheet_index] = {
            **spreadsheet_workflow,
            "error": "No current row to transform"
        }
        
        return {
            **state,
            "workflows": updated_workflows,
            "error_message": "No current row to transform",
            "current_step": "transformation_failed"
        }
    
    sales_ref = current_row.get("sales_request_ref", f"Row_{current_row_index}")
    
    # ============================================
    # DISPLAY RAW DATA
    # ============================================
    
    print(f"\n  📥 Raw Spreadsheet Data:")
    print(f"    Sales Ref: {sales_ref}")
    print(f"    Customer: {current_row.get('customer_company', 'N/A')}")
    print(f"    Contact: {current_row.get('customer_contact', 'N/A')}")
    print(f"    Discount: {current_row.get('sales_discount_percent', '0')}%")
    
    # ============================================
    # PRE-VALIDATION: CHECK REQUIRED FIELDS
    # ============================================
    
    required_raw_fields = ["customer_company", "customer_contact"]
    missing_raw_fields = [f for f in required_raw_fields if not current_row.get(f)]
    
    if missing_raw_fields:
        failure_reason = f"Missing required fields in raw data: {', '.join(missing_raw_fields)}"
        print(f"\n  ⚠️  {failure_reason}")
        print(f"  📝 Storing in failed_transformations for notification")
        
        # Store failure
        failed_transformations.append({
            "sales_ref": sales_ref,
            "row_index": current_row_index,
            "reason": failure_reason,
            "raw_data": current_row,
            "timestamp": None  # Can add timestamp if needed
        })
        
        # Update workflow - mark as failed but continue processing
        updated_workflows = workflows.copy()
        updated_workflows[spreadsheet_index] = {
            **spreadsheet_workflow,
            "transformed_row": None,
            "rows_failed": rows_failed + 1,
            "failed_transformations": failed_transformations,
            "current_row_index": current_row_index + 1,  # Move to next row
            "transformation_skipped": True  # Flag for routing
        }
        
        return {
            **state,
            "workflows": updated_workflows,
            "current_step": "transformation_skipped"
        }
    
    # Check if at least one product exists
    has_product = any([
        current_row.get("product_1"),
        current_row.get("product_2"),
        current_row.get("product_3")
    ])
    
    if not has_product:
        failure_reason = "No products found in order"
        print(f"\n  ⚠️  {failure_reason}")
        print(f"  📝 Storing in failed_transformations for notification")
        
        failed_transformations.append({
            "sales_ref": sales_ref,
            "row_index": current_row_index,
            "reason": failure_reason,
            "raw_data": current_row
        })
        
        updated_workflows = workflows.copy()
        updated_workflows[spreadsheet_index] = {
            **spreadsheet_workflow,
            "transformed_row": None,
            "rows_failed": rows_failed + 1,
            "failed_transformations": failed_transformations,
            "current_row_index": current_row_index + 1,
            "transformation_skipped": True
        }
        
        return {
            **state,
            "workflows": updated_workflows,
            "current_step": "transformation_skipped"
        }
    
    # ============================================
    # TRANSFORMATION RULES (PROMPT FOR LLM)
    # ============================================
    
    TRANSFORMATION_RULES = """
You are transforming raw sales data from SharePoint into structured Odoo invoice data.

INPUT FIELDS (from SharePoint):
- sales_request_ref: Sales order reference number
- date_raised: Date the order was created
- sales_person: Person who made the sale
- customer_company: Company name (REQUIRED)
- customer_contact: Contact person name (REQUIRED)
- trading_address: Company trading address
- delivery_address: Delivery address (may be different from trading)
- sales_discount_percent: Discount percentage (e.g., "10" means 10%)
- product_1, product_1_quantity, product_1_price_per_unit
- product_2, product_2_quantity, product_2_price_per_unit
- product_3, product_3_quantity, product_3_price_per_unit

OUTPUT STRUCTURE (JSON):
{
    "invoice_reference": "SO10001",
    "customer_name": "Ekho IT Services",
    "invoice_date": "2026-01-01",
    "products": [
        {
            "product_code": "DSK100",
            "description": "Oak Desk",
            "quantity": 23,
            "unit_price": 145.00,
            "line_total": 3335.00
        }
    ],
    "subtotal": 3335.00,
    "discount_percent": 10.0,
    "discount_amount": 333.50,
    "total": 3001.50,
    "delivery_address": "5 Brickhill Road, Milton Keynes, England, MK5 6EW",
    "notes": "Sales Person: Martin McDonagh"
}

TRANSFORMATION RULES:
1. Only include products that have ALL three fields (name, quantity, price)
2. Product format: "DSK100 - Oak Desk" → code: "DSK100", desc: "Oak Desk"
3. If product doesn't have "-", use whole text as description, code = "UNKNOWN"
4. Convert all numeric strings to numbers (int for qty, float for prices)
5. Calculate line_total = quantity * unit_price
6. Calculate subtotal = sum of all line totals
7. Calculate discount_amount = subtotal * (discount_percent / 100)
8. Calculate total = subtotal - discount_amount
9. Format dates as YYYY-MM-DD (if date_raised is missing, use today)
10. If delivery_address is empty, use trading_address

VALIDATION - If ANY of these fail, respond with error JSON:
- customer_company must exist
- At least one valid product
- All product quantities must be > 0
- All product prices must be > 0

ERROR RESPONSE FORMAT (if validation fails):
{
    "error": true,
    "reason": "Specific reason why transformation failed"
}

Return ONLY valid JSON, no extra text.
"""
    
    # ============================================
    # BUILD LLM PROMPT
    # ============================================
    
    import json
    
    prompt = f"""{TRANSFORMATION_RULES}

RAW DATA TO TRANSFORM:
{json.dumps(current_row, indent=2)}

Return the transformed invoice data as JSON (or error JSON if validation fails):"""
    
    # ============================================
    # CALL LLM FOR TRANSFORMATION
    # ============================================
    
    try:
        print(f"\n  🤖 Calling LLM for transformation...")
        
        llm_client = LLMClient()
        
        # transformed_data = await llm_client.call_llm(
        #     prompt=prompt
        # )
        # transformed_data = transformed_data.get("response", {})
        transformed_data  = {
    "invoice_reference": "SO10016",
    "customer_name": "Wrath Trading Limited",
    "invoice_date": "01/01/2026",
    "products": [
        {
            "product_code": "CHR100",
            "description": "Black Office Chairs",
            "quantity": 34,
            "unit_price": 89.99,
            "line_total": 3059.66,
            "subtotal": 3059.66,
            "discount_percent": 5.0,
            "discount_amount": 152.98,
            "total": 2906.68,
            "tax": "20%"
        },
        {
            "product_code": "CHR100",
            "description": "Black Office Chairs",
            "quantity": 34,
            "unit_price": 89.99,
            "line_total": 3059.66,
            "subtotal": 3059.66,
            "discount_percent": 5.0,
            "discount_amount": 152.98,
            "total": 2906.68,
        }
    ],
    "subtotal": 3059.66,
    "discount_percent": 5.0,
    "discount_amount": 152.98,
    "total": 2906.68,
    "delivery_address": "Upper Ground, London SE1 9PX",
    "notes": "Sales Person: Joan Gold",
}
        print(current_row)
        print("\n\n\n\n")

        # ============================================
        # PARSE LLM RESPONSE
        # ============================================
        
        # response_text = llm_response.strip()
        
        # # Remove markdown code blocks if present
        # if response_text.startswith("```json"):
        #     response_text = response_text.split("```json")[1].split("```")[0].strip()
        # elif response_text.startswith("```"):
        #     response_text = response_text.split("```")[1].split("```")[0].strip()
        
        # # Parse JSON
        # transformed_data = json.loads(response_text)
        
        # ============================================
        # CHECK IF LLM RETURNED ERROR
        # ============================================
        
        if transformed_data.get("error"):
            failure_reason = transformed_data.get("reason", "LLM reported validation error")
            print(f"\n  ⚠️  LLM Validation Failed: {failure_reason}")
            print(f"  📝 Storing in failed_transformations for notification")
            
            failed_transformations.append({
                "sales_ref": sales_ref,
                "row_index": current_row_index,
                "reason": f"LLM validation failed: {failure_reason}",
                "raw_data": current_row
            })
            
            updated_workflows = workflows.copy()
            updated_workflows[spreadsheet_index] = {
                **spreadsheet_workflow,
                "transformed_row": None,
                "rows_failed": rows_failed + 1,
                "failed_transformations": failed_transformations,
                "current_row_index": current_row_index + 1,
                "transformation_skipped": True
            }
            
            return {
                **state,
                "workflows": updated_workflows,
                "current_step": "transformation_skipped"
            }
        
        # ============================================
        # VALIDATE TRANSFORMED DATA
        # ============================================
        
        
        
        
        required_fields = ["invoice_reference", "customer_name", "products", "total"]
        missing_fields = [f for f in required_fields if f not in transformed_data]
        
        if missing_fields:
            failure_reason = f"Missing required fields in transformed output: {', '.join(missing_fields)}"
            print(f"\n  ⚠️  {failure_reason}")
            print(f"  📝 Storing in failed_transformations for notification")
            
            failed_transformations.append({
                "sales_ref": sales_ref,
                "row_index": current_row_index,
                "reason": failure_reason,
                "raw_data": current_row,
                "llm_output": transformed_data
            })
            
            updated_workflows = workflows.copy()
            updated_workflows[spreadsheet_index] = {
                **spreadsheet_workflow,
                "transformed_row": None,
                "rows_failed": rows_failed + 1,
                "failed_transformations": failed_transformations,
                "current_row_index": current_row_index + 1,
                "transformation_skipped": True
            }
            
            return {
                **state,
                "workflows": updated_workflows,
                "current_step": "transformation_skipped"
            }
        
        if not transformed_data.get("products") or len(transformed_data["products"]) == 0:
            failure_reason = "No products in transformed output"
            print(f"\n  ⚠️  {failure_reason}")
            print(f"  📝 Storing in failed_transformations for notification")
            
            failed_transformations.append({
                "sales_ref": sales_ref,
                "row_index": current_row_index,
                "reason": failure_reason,
                "raw_data": current_row,
                "llm_output": transformed_data
            })
            
            updated_workflows = workflows.copy()
            updated_workflows[spreadsheet_index] = {
                **spreadsheet_workflow,
                "transformed_row": None,
                "rows_failed": rows_failed + 1,
                "failed_transformations": failed_transformations,
                "current_row_index": current_row_index + 1,
                "transformation_skipped": True
            }
            
            return {
                **state,
                "workflows": updated_workflows,
                "current_step": "transformation_skipped"
            }
        
        # ============================================
        # DISPLAY TRANSFORMED DATA
        # ============================================
        
        print(f"\n  ✅ Transformation successful!")
        print(f"\n  📤 Transformed Invoice Data:")
        print(f"    Invoice Ref: {transformed_data.get('invoice_reference')}")
        print(f"    Customer: {transformed_data.get('customer_name')}")
        print(f"    Products: {len(transformed_data.get('products', []))}")
        print(f"    Subtotal: £{transformed_data.get('subtotal', 0):.2f}")
        print(f"    Discount: {transformed_data.get('discount_percent', 0)}% (£{transformed_data.get('discount_amount', 0):.2f})")
        print(f"    Total: £{transformed_data.get('total', 0):.2f}")
        
        print(f"\n  📦 Products:")
        for idx, product in enumerate(transformed_data.get('products', []), 1):
            print(f"    [{idx}] {product.get('product_code')} - {product.get('description')}")
            print(f"        Qty: {product.get('quantity')} × £{product.get('unit_price'):.2f} = £{product.get('line_total'):.2f}")
        
        # ============================================
        # UPDATE WORKFLOW WITH TRANSFORMED DATA
        # ============================================
        
        updated_workflows = workflows.copy()
        updated_workflows[spreadsheet_index] = {
            **spreadsheet_workflow,
            "transformed_row": transformed_data,
            "failed_transformations": failed_transformations,  # Keep existing failures
            "transformation_skipped": False,
            "error": None
        }
        
        return {
            **state,
            "workflows": updated_workflows,
            "current_step": "transformation_complete"
        }
    
    except json.JSONDecodeError as e:
        failure_reason = f"LLM response is not valid JSON: {str(e)}"
        print(f"\n  ⚠️  {failure_reason}")
        print(f"  Response: {llm_response[:200]}...")
        print(f"  📝 Storing in failed_transformations for notification")
        
        failed_transformations.append({
            "sales_ref": sales_ref,
            "row_index": current_row_index,
            "reason": failure_reason,
            "raw_data": current_row,
            "llm_response": llm_response[:500]
        })
        
        updated_workflows = workflows.copy()
        updated_workflows[spreadsheet_index] = {
            **spreadsheet_workflow,
            "transformed_row": None,
            "rows_failed": rows_failed + 1,
            "failed_transformations": failed_transformations,
            "current_row_index": current_row_index + 1,
            "transformation_skipped": True
        }
        
        return {
            **state,
            "workflows": updated_workflows,
            "current_step": "transformation_skipped"
        }
    
    except Exception as e:
        failure_reason = f"Unexpected error during transformation: {str(e)}"
        print(f"\n  ⚠️  {failure_reason}")
        import traceback
        traceback.print_exc()
        print(f"  📝 Storing in failed_transformations for notification")
        
        failed_transformations.append({
            "sales_ref": sales_ref,
            "row_index": current_row_index,
            "reason": failure_reason,
            "raw_data": current_row
        })
        
        updated_workflows = workflows.copy()
        updated_workflows[spreadsheet_index] = {
            **spreadsheet_workflow,
            "transformed_row": None,
            "rows_failed": rows_failed + 1,
            "failed_transformations": failed_transformations,
            "current_row_index": current_row_index + 1,
            "transformation_skipped": True
        }
        
        return {
            **state,
            "workflows": updated_workflows,
            "current_step": "transformation_skipped"
        }