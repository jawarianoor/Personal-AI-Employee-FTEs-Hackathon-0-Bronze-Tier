#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Orchestrator - Master process for the AI Employee.

The orchestrator:
1. Monitors the /Needs_Action folder for new items
2. Triggers Qwen Code to process pending items
3. Manages the approval workflow
4. Updates the Dashboard.md with current status
5. Logs all actions for audit trail

Usage:
    python orchestrator.py /path/to/vault

Example:
    python orchestrator.py ./AI_Employee_Vault
"""

import os
import sys
import subprocess
import json
import logging
from pathlib import Path
from datetime import datetime
from typing import Optional, List


class Orchestrator:
    """
    Main orchestrator for the AI Employee system.

    Coordinates between watchers, Qwen Code, and human approval workflows.
    """
    
    def __init__(self, vault_path: str, check_interval: int = 60):
        """
        Initialize the orchestrator.
        
        Args:
            vault_path: Path to the Obsidian vault root
            check_interval: Seconds between check cycles (default: 60)
        """
        self.vault_path = Path(vault_path).resolve()
        self.check_interval = check_interval
        
        # Folder paths
        self.needs_action = self.vault_path / 'Needs_Action'
        self.plans = self.vault_path / 'Plans'
        self.pending_approval = self.vault_path / 'Pending_Approval'
        self.approved = self.vault_path / 'Approved'
        self.rejected = self.vault_path / 'Rejected'
        self.done = self.vault_path / 'Done'
        self.logs = self.vault_path / 'Logs'
        self.dashboard = self.vault_path / 'Dashboard.md'
        
        # Ensure all folders exist
        for folder in [self.needs_action, self.plans, self.pending_approval, 
                       self.approved, self.rejected, self.done, self.logs]:
            folder.mkdir(parents=True, exist_ok=True)
        
        # Set up logging
        self.logger = logging.getLogger('Orchestrator')
        self.logger.setLevel(logging.INFO)
        
        if not self.logger.handlers:
            # Console handler
            console_handler = logging.StreamHandler()
            console_formatter = logging.Formatter(
                '%(asctime)s - %(levelname)s - %(message)s'
            )
            console_handler.setFormatter(console_formatter)
            self.logger.addHandler(console_handler)
            
            # File handler
            log_file = self.logs / f'{datetime.now().strftime("%Y-%m-%d")}.log'
            try:
                file_handler = logging.FileHandler(log_file)
                file_formatter = logging.Formatter(
                    '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
                )
                file_handler.setFormatter(file_formatter)
                self.logger.addHandler(file_handler)
            except Exception as e:
                self.logger.warning(f'Could not create log file: {e}')
        
        self.logger.info(f'Orchestrator initialized')
        self.logger.info(f'Vault: {self.vault_path}')
    
    def count_files(self, folder: Path) -> int:
        """Count non-hidden files in a folder."""
        if not folder.exists():
            return 0
        return len([f for f in folder.iterdir() if f.is_file() and not f.name.startswith('.')])
    
    def get_pending_items(self) -> List[Path]:
        """Get list of pending items in Needs_Action."""
        if not self.needs_action.exists():
            return []
        return [f for f in self.needs_action.iterdir() 
                if f.is_file() and not f.name.startswith('.')]
    
    def get_approval_items(self) -> List[Path]:
        """Get items awaiting approval."""
        if not self.pending_approval.exists():
            return []
        return [f for f in self.pending_approval.iterdir() 
                if f.is_file() and not f.name.startswith('.')]
    
    def get_approved_items(self) -> List[Path]:
        """Get approved items ready for execution."""
        if not self.approved.exists():
            return []
        return [f for f in self.approved.iterdir() 
                if f.is_file() and not f.name.startswith('.')]
    
    def update_dashboard(self):
        """Update Dashboard.md with current status."""
        if not self.dashboard.exists():
            self.logger.warning('Dashboard.md not found')
            return
        
        try:
            content = self.dashboard.read_text()
            
            # Count items
            pending_count = self.count_files(self.needs_action)
            approval_count = self.count_files(self.pending_approval)
            approved_count = self.count_files(self.approved)
            
            # Update timestamp
            content = content.replace(
                'last_updated: 2026-03-20T00:00:00Z',
                f'last_updated: {datetime.now().isoformat()}Z'
            )
            
            # Update status table
            old_status = '| Pending Actions | 0 | - |'
            new_status = f'| Pending Actions | {pending_count} | - |'
            content = content.replace(old_status, new_status)
            
            old_approval = '| Awaiting Approval | 0 | - |'
            new_approval = f'| Awaiting Approval | {approval_count} | - |'
            content = content.replace(old_approval, new_approval)
            
            self.dashboard.write_text(content)
            self.logger.debug('Dashboard updated')
            
        except Exception as e:
            self.logger.error(f'Error updating dashboard: {e}')
    
    def trigger_qwen_processing(self) -> bool:
        """
        Trigger Qwen Code to process items in Needs_Action.

        Returns:
            bool: True if processing was triggered, False otherwise
        """
        pending = self.get_pending_items()

        if not pending:
            self.logger.debug('No pending items to process')
            return False

        self.logger.info(f'Found {len(pending)} pending item(s)')

        # Create a processing prompt (single line for shell compatibility)
        prompt = 'Process all files in /Needs_Action folder. For each file: 1) Read and understand the content 2) Determine what action is needed 3) Create a plan in /Plans folder 4) If action requires approval, create file in /Pending_Approval 5) If no approval needed, execute the action 6) Move processed files to /Done. Follow the rules in /Company_Handbook.md. Update /Dashboard.md with progress.'

        # Try to run Qwen Code
        try:
            # Check if qwen command exists (use shell=True on Windows)
            result = subprocess.run(
                'qwen --version',
                capture_output=True,
                text=True,
                timeout=10,
                shell=True  # Required on Windows to find npm global binaries
            )

            if result.returncode == 0:
                self.logger.info('Qwen Code found, triggering processing...')

                # Run Qwen Code with the vault as working directory
                # Use -p flag for non-interactive prompt mode
                # Use -y flag for YOLO mode (auto-approve tool actions)
                # Escape quotes in prompt for shell execution
                escaped_prompt = prompt.replace('"', '\\"')
                
                qwen_process = subprocess.Popen(
                    f'qwen -p "{escaped_prompt}" -y',
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    cwd=str(self.vault_path),
                    shell=True  # Required on Windows
                )

                # Wait for completion
                stdout, stderr = qwen_process.communicate(timeout=300)
                
                # Log output if available
                if stdout:
                    self.logger.info(f'Qwen processed the request')
                    # Log first few lines of output
                    output_lines = stdout.strip().split('\n')[:5]
                    for line in output_lines:
                        self.logger.debug(f'Qwen: {line}')
                if stderr:
                    self.logger.warning(f'Qwen warnings: {stderr[:500]}')

                self.logger.info('Qwen Code processing complete')
                return True
            else:
                self.logger.warning(f'Qwen Code not available (exit code {result.returncode}), skipping processing')
                return False

        except FileNotFoundError:
            self.logger.warning('Qwen Code command not found. Make sure it is installed: npm install -g @anthropic/qwen-code')
            return False
        except subprocess.TimeoutExpired:
            self.logger.warning('Qwen Code processing timed out')
            return False
        except Exception as e:
            self.logger.error(f'Error triggering Qwen Code: {e}')
            return False
    
    def process_approved_items(self):
        """
        Process items that have been approved.
        
        In Bronze tier, this just logs the approval and moves to Done.
        Higher tiers would execute actual actions via MCP servers.
        """
        approved = self.get_approved_items()
        
        for item in approved:
            self.logger.info(f'Processing approved item: {item.name}')
            
            # Log the approval
            log_entry = {
                'timestamp': datetime.now().isoformat(),
                'action': 'approval_processed',
                'file': item.name,
                'status': 'moved_to_done'
            }
            
            log_file = self.logs / f'{datetime.now().strftime("%Y-%m-%d")}.json'
            try:
                if log_file.exists():
                    logs = json.loads(log_file.read_text())
                else:
                    logs = []
                logs.append(log_entry)
                log_file.write_text(json.dumps(logs, indent=2))
            except Exception as e:
                self.logger.error(f'Error writing log: {e}')
            
            # Move to Done
            dest = self.done / item.name
            item.rename(dest)
            self.logger.info(f'Moved to Done: {dest.name}')
    
    def log_activity(self, activity_type: str, details: str):
        """Log an activity entry."""
        log_entry = {
            'timestamp': datetime.now().isoformat(),
            'type': activity_type,
            'details': details
        }
        
        log_file = self.logs / f'{datetime.now().strftime("%Y-%m-%d")}.json'
        try:
            if log_file.exists():
                logs = json.loads(log_file.read_text())
            else:
                logs = []
            logs.append(log_entry)
            log_file.write_text(json.dumps(logs, indent=2))
        except Exception as e:
            self.logger.error(f'Error writing log: {e}')
    
    def run_cycle(self):
        """Run one complete orchestration cycle."""
        self.logger.debug('Starting orchestration cycle')

        # Update dashboard
        self.update_dashboard()

        # Trigger Qwen processing
        self.trigger_qwen_processing()

        # Process approved items
        self.process_approved_items()

        self.logger.debug('Orchestration cycle complete')
    
    def run(self):
        """Main run loop."""
        self.logger.info('Starting Orchestrator...')
        self.logger.info(f'Check interval: {self.check_interval}s')
        self.logger.info('Press Ctrl+C to stop')
        
        try:
            while True:
                self.run_cycle()
                time.sleep(self.check_interval)
                
        except KeyboardInterrupt:
            self.logger.info('Orchestrator stopped by user')
        except Exception as e:
            self.logger.error(f'Fatal error: {e}')
            raise


# Import time at module level (needed for run loop)
import time


def main():
    """Main entry point."""
    if len(sys.argv) < 2:
        print("Usage: python orchestrator.py <vault_path> [check_interval]")
        print("\nExample:")
        print("  python orchestrator.py ./AI_Employee_Vault")
        print("  python orchestrator.py ./AI_Employee_Vault 30")
        sys.exit(1)
    
    vault_path = Path(sys.argv[1]).resolve()
    check_interval = int(sys.argv[2]) if len(sys.argv) > 2 else 60
    
    if not vault_path.exists():
        print(f"Error: Vault path does not exist: {vault_path}")
        sys.exit(1)
    
    orchestrator = Orchestrator(str(vault_path), check_interval)
    orchestrator.run()


if __name__ == '__main__':
    main()
