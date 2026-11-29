"""Start the standard ADK development interface, or inspect templates without a key."""
import argparse
import json
import os
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["web", "voice", "chat", "catalog", "check"])
    parser.add_argument("--port", type=int, default=int(os.getenv('PORT', '8000')))
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()
    if args.command == "catalog":
        from civic_agent.catalog import PROFILES
        print(json.dumps([p.export() for p in PROFILES.values()], ensure_ascii=False, indent=2))
    elif args.command == "check":
        from civic_agent.agent import root_agent
        from civic_agent.catalog import PROFILES
        print(f"ADK agent loaded: {root_agent.name}; {len(PROFILES)} templates; {len(root_agent.tools)} tools.")
        print("Configured providers:", root_agent.model.availability())
        print("No API request made. Real conversation requires a Google or xAI key and model access.")
    else:
        agent_dir = str(Path(__file__).resolve().parent / "civic_agent")
        if args.command == "voice":
            from voice_server import create_voice_app
            import uvicorn
            uvicorn.run(create_voice_app(), host=args.host, port=args.port)
        elif args.command == "web":
            from google.adk.cli.fast_api import get_fast_api_app
            import uvicorn
            app = get_fast_api_app(agents_dir=agent_dir, web=True,
                                  session_service_uri="memory://", use_local_storage=False,
                                  bind_host="127.0.0.1", max_llm_calls=30)
            uvicorn.run(app, host="127.0.0.1", port=args.port)
        else:
            from google.adk.cli.cli_tools_click import main as adk
            adk.main(args=["run", agent_dir], prog_name="adk")


if __name__ == "__main__":
    main()
