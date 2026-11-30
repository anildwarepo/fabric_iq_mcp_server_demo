# PowerShell script to run the Fabric Data Agent with authentication
# Replace 'YOUR_FABRIC_TOKEN_HERE' with your actual Microsoft Fabric authentication token


$env:FABRIC_TOKEN = (az account get-access-token --resource https://api.fabric.microsoft.com/ --query accessToken -o tsv)

C:/repos/fabric_data_agent_mcp_server/.venv/Scripts/python.exe .\fabric_data_agent.py