#!/usr/bin/env python3
"""
Time Tracker CLI
A lightweight, privacy-focused CLI tool for tracking your daily work activity.

Usage:
    tt start <category> <description>  # Start timer
    tt stop                            # Stop timer & log
    tt pause                           # Pause timer
    tt resume                          # Resume timer
    tt cancel                          # Cancel current timer
    tt status                          # Check current timer
    tt log                             # Manual entry mode
    tt summary [date]                  # View daily summary
    tt sync                            # Git operations

Format: YYYY-MM-DD HH:MM HH:MM category description
Data File: YYYY.log (e.g., 2025.log)
Privacy Design: Manual input only - no automatic fetching of commit history.
"""

import os
import sys
import json
import subprocess
from datetime import datetime, timedelta

__version__ = "0.1.0"


# Configuration
TIMER_STATE_FILE = ".current_timer.json"
# Progress log file format changed from progressYYYY.md to YYYY.log
# PROGRESS_FILE_PREFIX variable is removed as filename is now just the year.


def get_current_date():
    """Return the current date in YYYY-MM-DD format."""
    return datetime.now().strftime("%Y-%m-%d")


def get_current_time():
    """Return the current time in HH:MM format."""
    return datetime.now().strftime("%H:%M")


def get_current_year():
    """Return the current year."""
    return datetime.now().strftime("%Y")


_WEEKDAY_NAMES = {
    'mon': 0, 'monday': 0,
    'tue': 1, 'tuesday': 1,
    'wed': 2, 'wednesday': 2,
    'thu': 3, 'thursday': 3,
    'fri': 4, 'friday': 4,
    'sat': 5, 'saturday': 5,
    'sun': 6, 'sunday': 6,
}


def parse_date_input(raw):
    """Resolve shorthand date strings to YYYY-MM-DD.

    Supported shortcuts:
      (empty)          → today
      y / yesterday    → yesterday
      -1, -2, ...      → N days ago
      mon/tue/... (full or 3-letter) → most recent past occurrence of that weekday
      5  /  05         → 5th of the current month
      YYYY-MM-DD       → used as-is
    """
    raw = raw.strip()
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)

    if not raw:
        return today.strftime("%Y-%m-%d")

    lower = raw.lower()

    # 'y' or 'yesterday'
    if lower in ('y', 'yesterday'):
        return (today - timedelta(days=1)).strftime("%Y-%m-%d")

    # Negative offset: -1, -2, ...
    if lower.startswith('-') and lower[1:].isdigit():
        days_back = int(lower[1:])
        return (today - timedelta(days=days_back)).strftime("%Y-%m-%d")

    # Weekday name: mon, tue, monday, ...
    if lower in _WEEKDAY_NAMES:
        target_wd = _WEEKDAY_NAMES[lower]
        current_wd = today.weekday()
        days_back = (current_wd - target_wd) % 7
        if days_back == 0:
            days_back = 7  # Same weekday → go back a full week
        return (today - timedelta(days=days_back)).strftime("%Y-%m-%d")

    # Day-of-month shorthand: 1-31 (or zero-padded)
    if raw.isdigit() and 1 <= int(raw) <= 31:
        day = int(raw)
        try:
            candidate = today.replace(day=day)
            # If the day is in the future, go back a month
            if candidate > today:
                if candidate.month == 1:
                    candidate = candidate.replace(year=candidate.year - 1, month=12)
                else:
                    candidate = candidate.replace(month=candidate.month - 1)
            return candidate.strftime("%Y-%m-%d")
        except ValueError:
            pass  # Invalid day for month; fall through to literal parse

    # Full date literal
    try:
        parsed = datetime.strptime(raw, "%Y-%m-%d")
        return parsed.strftime("%Y-%m-%d")
    except ValueError:
        pass

    print(f"⚠️  Could not parse '{raw}' as a date — using today.")
    return today.strftime("%Y-%m-%d")


def get_week_date_range(reference_date=None):
    """Return (start_date, end_date) for the week containing reference_date.
    Week starts on Monday."""
    if reference_date is None:
        reference_date = datetime.now()
    elif isinstance(reference_date, str):
        reference_date = datetime.strptime(reference_date, "%Y-%m-%d")
    
    # Get Monday of the current week
    start_of_week = reference_date - timedelta(days=reference_date.weekday())
    end_of_week = start_of_week + timedelta(days=6)
    
    return start_of_week.strftime("%Y-%m-%d"), end_of_week.strftime("%Y-%m-%d")


def get_month_date_range(reference_date=None):
    """Return (start_date, end_date) for the month containing reference_date."""
    if reference_date is None:
        reference_date = datetime.now()
    elif isinstance(reference_date, str):
        reference_date = datetime.strptime(reference_date, "%Y-%m-%d")
    
    # First day of month
    start_of_month = reference_date.replace(day=1)
    
    # Last day of month
    if reference_date.month == 12:
        end_of_month = reference_date.replace(day=31)
    else:
        end_of_month = reference_date.replace(month=reference_date.month + 1, day=1) - timedelta(days=1)
    
    return start_of_month.strftime("%Y-%m-%d"), end_of_month.strftime("%Y-%m-%d")


def parse_entries_in_range(filename, start_date, end_date):
    """Parse all entries within a date range (inclusive)."""
    entries = []
    
    if not os.path.exists(filename):
        return entries
    
    with open(filename, 'r') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            
            parts = line.split()
            if len(parts) < 5:
                continue
            
            entry_date = parts[0]
            
            # Check if entry is within date range
            if start_date <= entry_date <= end_date:
                start_time = parts[1]
                end_time = parts[2]
                category = parts[3].strip()
                description = ' '.join(parts[4:])
                
                hours, minutes = calculate_duration(start_time, end_time)
                total_minutes = hours * 60 + minutes
                
                entries.append({
                    'date': entry_date,
                    'start': start_time,
                    'end': end_time,
                    'category': category,
                    'description': description,
                    'minutes': total_minutes
                })
    
    return entries


def generate_summary_report(entries, title):
    """Generate and print a summary report from entries."""
    if not entries:
        print(f"❌ No entries found for {title}")
        return
    
    # Calculate totals by category
    category_totals = {}
    daily_totals = {}
    
    for entry in entries:
        cat = entry['category']
        date = entry['date']
        
        if cat not in category_totals:
            category_totals[cat] = {'minutes': 0, 'count': 0}
        category_totals[cat]['minutes'] += entry['minutes']
        category_totals[cat]['count'] += 1
        
        if date not in daily_totals:
            daily_totals[date] = 0
        daily_totals[date] += entry['minutes']
    
    # Display summary
    print("\n" + "═" * 60)
    print(f"📊 {title}")
    print("═" * 60)
    
    # Category breakdown
    print("\n📁 BY CATEGORY:")
    print("─" * 40)
    
    total_minutes = 0
    for cat in sorted(category_totals.keys()):
        mins = category_totals[cat]['minutes']
        count = category_totals[cat]['count']
        hours = mins // 60
        remaining_mins = mins % 60
        total_minutes += mins
        pct = (mins / sum(c['minutes'] for c in category_totals.values())) * 100
        print(f"  {cat:6}  {hours:3}h {remaining_mins:02d}m  ({count:2} blocks)  {pct:5.1f}%")
    
    print("─" * 40)
    total_hours = total_minutes // 60
    total_mins = total_minutes % 60
    print(f"  {'TOTAL':6}  {total_hours:3}h {total_mins:02d}m")
    
    # Daily breakdown
    if len(daily_totals) > 1:
        print("\n📅 BY DAY:")
        print("─" * 40)
        for date in sorted(daily_totals.keys()):
            mins = daily_totals[date]
            hours = mins // 60
            remaining_mins = mins % 60
            print(f"  {date}  {hours:2}h {remaining_mins:02d}m")
        
        # Average per day
        avg_mins = total_minutes // len(daily_totals)
        avg_hours = avg_mins // 60
        avg_remaining = avg_mins % 60
        print("─" * 40)
        print(f"  {'Average':10}  {avg_hours:2}h {avg_remaining:02d}m/day")
    
    print("═" * 60)


def get_progress_filename():
    """
    Return the progress filename for the current year in YYYY.log format.
    (e.g., 2025.log)
    """
    # Modified to return YYYY.log
    return f"{get_current_year()}.log"


def load_timer_state():
    """Load the current timer state from file."""
    if os.path.exists(TIMER_STATE_FILE):
        try:
            with open(TIMER_STATE_FILE, 'r') as f:
                return json.load(f)
        except json.JSONDecodeError:
            return None
    return None


def save_timer_state(state):
    """Save the timer state to file."""
    with open(TIMER_STATE_FILE, 'w') as f:
        json.dump(state, f, indent=2)


def delete_timer_state():
    """Delete the timer state file."""
    if os.path.exists(TIMER_STATE_FILE):
        os.remove(TIMER_STATE_FILE)


def calculate_duration(start_time, end_time):
    """Calculate duration between two HH:MM times."""
    start = datetime.strptime(start_time, "%H:%M")
    end = datetime.strptime(end_time, "%H:%M")

    # Handle overnight sessions
    if end < start:
        end += timedelta(days=1)

    duration = end - start
    hours = duration.seconds // 3600
    minutes = (duration.seconds % 3600) // 60

    return hours, minutes


def format_duration(hours, minutes):
    """Format duration as readable string."""
    if hours > 0:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"


def write_entry_to_file(entry, filename):
    """Append entry to progress file."""
    if not os.path.exists(filename):
        open(filename, 'w').close()

    with open(filename, 'a') as f:
        f.write(entry + '\n')


def confirm_action(prompt):
    """Ask user for yes/no confirmation."""
    while True:
        response = input(f"{prompt} (y/n): ").lower().strip()
        if response in ['y', 'yes']:
            return True
        elif response in ['n', 'no']:
            return False
        else:
            print("Please enter 'y' or 'n'.")


# ============================================================================
# COMMAND: START TIMER
# ============================================================================


# ============================================================================
# COMMAND: START TIMER
# ============================================================================

def cmd_start(args):
    """Start a new timer."""
    if len(args) < 2:
        print("❌ Usage: tt start <category> <description>")
        print("    Example: tt start dev 'working on API'")
        return

    # Check if timer already running
    current_timer = load_timer_state()
    if current_timer:
        print(f"⚠️  Timer already running:")
        print(f"    {current_timer['category']} - {current_timer['description']}")
        print(f"    Started: {current_timer['start_time']}")
        print("\n💡 Use 'stop' to end it or 'cancel' to discard it.")
        return

    category = args[0].lower().ljust(5)[:5]
    description = ' '.join(args[1:])

    timer_state = {
        'date': get_current_date(),
        'start_time': get_current_time(),
        'category': category,
        'description': description,
        'status': 'running',
        'accumulated_minutes': 0
    }

    save_timer_state(timer_state)

    print("⏱️  Timer started!")
    print(f"    Category: {category.strip()}")
    print(f"    Task: {description}")
    print(f"    Started: {timer_state['start_time']}")


# ============================================================================
# COMMAND: STOP TIMER
# ============================================================================

def cmd_stop(args):
    """Stop the current timer and log entry."""
    current_timer = load_timer_state()

    if not current_timer:
        print("❌ No timer currently running.")
        print("💡 Use 'start' to begin tracking.")
        return

    end_time = get_current_time()
    
    # Calculate duration
    active_minutes = 0
    
    # Add banked time
    accumulated = current_timer.get('accumulated_minutes', 0)
    active_minutes += accumulated
    
    # Add current session time if running
    if current_timer.get('status') != 'paused':
        current_hrs, current_mins = calculate_duration(current_timer['start_time'], end_time)
        active_minutes += (current_hrs * 60) + current_mins
    
    # Calculate artificial start time to match duration
    # This ensures log file duration strictly matches active work time
    end_dt = datetime.strptime(end_time, "%H:%M")
    start_dt = end_dt - timedelta(minutes=active_minutes)
    
    # Handle day wrap for start time calculation if needed
    # (Simplified: assumes same day for display, but duration is what matters)
    adjusted_start_time = start_dt.strftime("%H:%M")
    
    # For display/logging
    hours = active_minutes // 60
    minutes = active_minutes % 60

    # Format entry
    original_date = current_timer['date']
    entry = (f"{original_date} {adjusted_start_time} {end_time}  "
             f"{current_timer['category']}  {current_timer['description']}")

    # Preview
    print("\n" + "─" * 60)
    print("⏱️  TIMER STOPPED")
    if accumulated > 0:
        print(f"    (Includes {accumulated}m from previous sessions)")
    print("─" * 60)
    print(entry)
    print(f"Duration: {format_duration(hours, minutes)}")
    print("─" * 60)

    if confirm_action("\nSave this entry?"):
        filename = get_progress_filename()
        write_entry_to_file(entry, filename)
        print(f"✅ Entry saved to {filename}")
        delete_timer_state()
    else:
        print("❌ Entry discarded (timer still active)")
        print("💡 Use 'cancel' to discard the timer completely")


# ============================================================================
# COMMAND: PAUSE TIMER
# ============================================================================

def cmd_pause(args):
    """Pause the current timer."""
    current_timer = load_timer_state()
    
    if not current_timer:
        print("❌ No timer running.")
        return
        
    if current_timer.get('status') == 'paused':
        print("⚠️  Timer is already paused.")
        return
        
    # Calculate current session duration
    current_time = get_current_time()
    hrs, mins = calculate_duration(current_timer['start_time'], current_time)
    session_minutes = (hrs * 60) + mins
    
    # Update state
    current_timer['accumulated_minutes'] = current_timer.get('accumulated_minutes', 0) + session_minutes
    current_timer['status'] = 'paused'
    
    save_timer_state(current_timer)
    
    print("⏸️  Timer paused")
    print(f"    Banked time: {format_duration(0, current_timer['accumulated_minutes'])}")


# ============================================================================
# COMMAND: RESUME TIMER
# ============================================================================

def cmd_resume(args):
    """Resume a paused timer."""
    current_timer = load_timer_state()
    
    if not current_timer:
        print("❌ No timer found.")
        return
        
    if current_timer.get('status') != 'paused':
        print("⚠️  Timer is not paused.")
        return
        
    # Update state
    current_timer['start_time'] = get_current_time()
    current_timer['status'] = 'running'
    
    save_timer_state(current_timer)
    
    print("▶️  Timer resumed")
    print(f"    Started at: {current_timer['start_time']}")


# ============================================================================
# COMMAND: CANCEL TIMER
# ============================================================================

def cmd_cancel(args):
    """Cancel the current timer without logging."""
    current_timer = load_timer_state()

    if not current_timer:
        print("❌ No timer currently running.")
        return

    print(f"\n⚠️  Current timer:")
    print(f"    {current_timer['category'].strip()} - {current_timer['description']}")
    
    if current_timer.get('status') == 'paused':
        banked = current_timer.get('accumulated_minutes', 0)
        print(f"    Status: PAUSED (Banked: {banked}m)")
    else:
        print(f"    Started: {current_timer['start_time']}")

    if confirm_action("\nDiscard this timer?"):
        delete_timer_state()
        print("🗑️  Timer cancelled")
    else:
        print("Timer remains active")


# ============================================================================
# COMMAND: STATUS
# ============================================================================

def cmd_status(args):
    """Check current timer status."""
    current_timer = load_timer_state()

    if not current_timer:
        print("⏸️  No timer currently running")
        print("💡 Use 'start <category> <description>' to begin tracking")
        return

    # Calculate totals
    accumulated = current_timer.get('accumulated_minutes', 0)
    current_session = 0
    
    is_paused = current_timer.get('status') == 'paused'
    
    if not is_paused:
        current_time = get_current_time()
        hrs, mins = calculate_duration(current_timer['start_time'], current_time)
        current_session = (hrs * 60) + mins
        
    total_minutes = accumulated + current_session
    hours = total_minutes // 60
    minutes = total_minutes % 60

    print("\n" + "═" * 60)
    if is_paused:
        print("⏸️  CURRENTLY PAUSED")
    else:
        print("⏱️  CURRENTLY TRACKING")
    print("═" * 60)
    print(f"Category:     {current_timer['category'].strip()}")
    print(f"Task:         {current_timer['description']}")
    if is_paused:
        print(f"Status:       PAUSED")
    else:
        print(f"Current seg:  {current_timer['start_time']} (running)")
    
    print(f"Total time:   {format_duration(hours, minutes)}")
    print("═" * 60)


# ============================================================================
# COMMAND: MANUAL LOG
# ============================================================================

def cmd_log(args):
    """Interactive manual entry mode."""
    print("\n" + "═" * 60)
    print("  📝 MANUAL ENTRY MODE")
    print("═" * 60)

    filename = get_progress_filename()

    # Show recent entries
    if os.path.exists(filename):
        with open(filename, 'r') as f:
            lines = f.readlines()
        if lines:
            print(f"\n📜 Last 5 entries from {filename}:")
            print("─" * 60)
            for line in lines[-5:]:
                print(line.rstrip())
            print("─" * 60)

    while True:
        print("\n" + "─" * 60)
        print("NEW ENTRY  (Ctrl+C to quit)")
        print("─" * 60)

        try:
            # Date
            print("  Date shortcuts: y=yesterday  -1/-2=N days ago  mon/tue/…=last weekday  5=5th of month")
            date_input = input(f"Date (default: {get_current_date()}): ").strip()
            date = parse_date_input(date_input)

            # Times
            start_time = input(f"Start time (HH:MM, default: {get_current_time()}): ").strip()
            if not start_time:
                start_time = get_current_time()

            end_time = input("End time (HH:MM): ").strip()
            if not end_time:
                print("❌ End time required")
                continue

            # Category
            print("\nCommon: dev, misc, learn, meet, break")
            category = input("Category: ").strip().lower().ljust(5)[:5]

            # Description
            description = input("Description: ").strip()

            # Calculate duration
            hours, minutes = calculate_duration(start_time, end_time)

            # Format entry
            entry = f"{date} {start_time} {end_time}  {category}  {description}"

            # Preview
            print("\n─" * 60)
            print("PREVIEW:")
            print(entry)
            print(f"Duration: {format_duration(hours, minutes)}")
            print("─" * 60)

            if confirm_action("Save this entry?"):
                write_entry_to_file(entry, filename)
                print(f"✅ Entry saved to {filename}")
            else:
                print("❌ Entry discarded")

            if not confirm_action("\nAdd another entry?"):
                break

        except KeyboardInterrupt:
            print("\n\n👋 Exiting log mode.")
            break


# ============================================================================
# COMMAND: SUMMARY
# ============================================================================

def cmd_summary(args):
    """Display daily summary of logged time."""
    date = args[0] if args else get_current_date()
    filename = get_progress_filename()

    if not os.path.exists(filename):
        print(f"❌ No entries found in {filename}")
        return

    # Parse entries for the specified date
    entries = []
    with open(filename, 'r') as f:
        for line in f:
            if line.strip() and line.startswith(date):
                parts = line.strip().split()
                if len(parts) >= 5:
                    entry_date = parts[0]
                    start = parts[1]
                    end = parts[2]
                    category = parts[3].strip()
                    description = ' '.join(parts[4:])

                    hours, minutes = calculate_duration(start, end)
                    total_minutes = hours * 60 + minutes

                    entries.append({
                        'start': start,
                        'end': end,
                        'category': category,
                        'description': description,
                        'minutes': total_minutes
                    })

    if not entries:
        print(f"❌ No entries found for {date}")
        return

    # Calculate totals by category
    category_totals = {}
    for entry in entries:
        cat = entry['category']
        if cat not in category_totals:
            category_totals[cat] = {'minutes': 0, 'count': 0}
        category_totals[cat]['minutes'] += entry['minutes']
        category_totals[cat]['count'] += 1

    # Display summary
    print("\n" + "═" * 60)
    print(f"📊 SUMMARY FOR {date}")
    print("═" * 60)

    total_minutes = 0
    for cat in sorted(category_totals.keys()):
        mins = category_totals[cat]['minutes']
        count = category_totals[cat]['count']
        hours = mins // 60
        remaining_mins = mins % 60
        total_minutes += mins
        print(f"{cat}:  {hours}h {remaining_mins:02d}m  ({count} blocks)")

    print("─" * 60)
    total_hours = total_minutes // 60
    total_mins = total_minutes % 60
    print(f"TOTAL: {total_hours}h {total_mins:02d}m")
    print("═" * 60)


# ============================================================================
# COMMAND: WEEKLY SUMMARY
# ============================================================================

def cmd_week(args):
    """Display weekly summary of logged time."""
    # Parse optional date argument
    reference_date = args[0] if args else None
    
    start_date, end_date = get_week_date_range(reference_date)
    filename = get_progress_filename()
    
    entries = parse_entries_in_range(filename, start_date, end_date)
    
    title = f"WEEKLY SUMMARY ({start_date} to {end_date})"
    generate_summary_report(entries, title)


# ============================================================================
# COMMAND: MONTHLY SUMMARY
# ============================================================================

def cmd_month(args):
    """Display monthly summary of logged time."""
    # Parse optional date argument
    reference_date = args[0] if args else None
    
    start_date, end_date = get_month_date_range(reference_date)
    filename = get_progress_filename()
    
    entries = parse_entries_in_range(filename, start_date, end_date)
    
    # Get month name
    month_date = datetime.strptime(start_date, "%Y-%m-%d")
    month_name = month_date.strftime("%B %Y")
    
    title = f"MONTHLY SUMMARY - {month_name}"
    generate_summary_report(entries, title)


# ============================================================================
# COMMAND: GIT SYNC
# ============================================================================

def run_git_command(command):
    """Execute a git command."""
    try:
        result = subprocess.run(command, shell=True, check=True,
                             capture_output=True, text=True)
        print(f"  ✓ {command}")
        if result.stdout:
            print(f"    {result.stdout.strip()}")
        return True
    except subprocess.CalledProcessError as e:
        print(f"  ✗ Error: {command}")
        print(f"    {e.stderr.strip()}")
        return False


def cmd_sync(args):
    """Sync progress file to GitHub."""
    filename = get_progress_filename()

    if not os.path.exists(filename):
        print(f"❌ {filename} not found")
        return

    print("\n" + "═" * 60)
    print("  🔧 GIT SYNC")
    print("═" * 60)

    date = get_current_date()

    if not confirm_action(f"Stage {filename} for commit?"):
        print("Sync cancelled")
        return

    if not run_git_command(f"git add {filename}"):
        return

    commit_msg = f"Log: {date} - Time tracking update"
    if not confirm_action(f"Commit with message: '{commit_msg}'?"):
        print("Sync cancelled")
        return

    if not run_git_command(f'git commit -m "{commit_msg}"'):
        return

    if confirm_action("Push to remote repository?"):
        if run_git_command("git push"):
            print("\n🎉 Successfully synced to GitHub!")


# ============================================================================
# COMMAND: CALC
# ============================================================================

def cmd_calc(args):
    """Calculate total time spent on a particular task or keyword."""
    if not args:
        print("❌ Usage: tt calc <keyword>")
        print("    Example: tt calc \"bluedot\"")
        return

    keyword = ' '.join(args).lower()
    
    import glob
    log_files = glob.glob("*.log")
    
    if not log_files:
        print("❌ No log files found in the current directory.")
        return

    entries = []
    for filename in sorted(log_files):
        with open(filename, 'r') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                
                parts = line.split()
                if len(parts) >= 5:
                    entry_date = parts[0]
                    start_time = parts[1]
                    end_time = parts[2]
                    category = parts[3].strip()
                    description = ' '.join(parts[4:])
                    
                    if keyword in description.lower() or keyword in category.lower():
                        hours, minutes = calculate_duration(start_time, end_time)
                        total_minutes = hours * 60 + minutes
                        entries.append({
                            'date': entry_date,
                            'start': start_time,
                            'end': end_time,
                            'category': category,
                            'description': description,
                            'minutes': total_minutes
                        })
                        
    if not entries:
        print(f"❌ No entries found matching '{keyword}'")
        return
        
    title = f"TOTAL TIME FOR: '{keyword}'"
    generate_summary_report(entries, title)


# ============================================================================
# COMMAND: HELP
# ============================================================================

def cmd_help(args):
    """Display help information."""
    print("""
⏱️  TIME TRACKING CLI

LIVE TIMER MODE:
  start <category> <description>  Start tracking time
  stop                            Stop timer and save entry
  pause                           Pause timer
  resume                          Resume timer
  cancel                          Discard current timer
  status                          Check current timer

MANUAL ENTRY MODE:
  log                             Enter manual time entries

ANALYSIS:
  summary [date]                  Show daily summary (default: today)
  week [date]                     Show weekly summary (default: this week)
  month [date]                    Show monthly summary (default: this month)
  calc <keyword>                  Calculate total time for a task/keyword

VERSION CONTROL:
  sync                            Git add, commit, and push

DATA FILE:
  Logs are saved to YYYY.log (e.g., 2025.log)

EXAMPLES:
  tt start dev "working on API endpoints"
  tt stop
  tt status
  tt log
  tt summary 2025-11-26
  tt week
  tt month 2025-12-15
  tt calc bluedot
  tt sync

COMMON CATEGORIES:
  dev, misc, learn, meet, break
""")


# ============================================================================
# MAIN
# ============================================================================

def main():
    """Main CLI router."""
    if len(sys.argv) < 2:
        cmd_help([])
        return

    command = sys.argv[1].lower()
    args = sys.argv[2:]

    commands = {
        'start': cmd_start,
        'stop': cmd_stop,
        'pause': cmd_pause,
        'resume': cmd_resume,
        'cancel': cmd_cancel,
        'status': cmd_status,
        'log': cmd_log,
        'summary': cmd_summary,
        'week': cmd_week,
        'month': cmd_month,
        'calc': cmd_calc,
        'sync': cmd_sync,
        'help': cmd_help
    }

    if command in commands:
        commands[command](args)
    else:
        print(f"❌ Unknown command: {command}")
        print("💡 Use 'help' to see available commands")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n👋 Bye!")