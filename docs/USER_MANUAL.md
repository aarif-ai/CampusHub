# CampusHub user manual

For students, organizers, the logistics team and the Department. No technical knowledge needed.

**Signing in**: open the CampusHub address, choose **Log in**, enter your username (or email) and password. Students create their own account with **Create account** (username, email, password, confirm). The Organizer and Logistics accounts are not self-registered: the Department creates the Organizer account, and the Organizer creates the Logistics account. Use **Sign out** (bottom of the left menu) when you finish on a shared computer.

---

## Creating your student account

1. Choose **Create account**.
2. **Username** must look like `firstname.lastname`: lowercase letters, one dot, optionally a number at the end if the name is taken (for example `rahul.sharma` or `rahul.sharma01`). The form shows this format. If your username is taken you are told and a free one is suggested.
3. Enter your email, a password (at least 8 characters with a letter and a number) and confirm it.
4. You can sign in at once. Your account starts as **Verification pending**.

## Getting verified

Complete your profile (photo, phone, department, branch, semester, section, optional student ID, skills, interests, bio, links) and the Organizer will review it. Until you are verified you can browse events, read announcements and edit your profile, but **registering for official events, volunteering and certificates need verification**. If you try, the page explains why.

| Status | Meaning |
|--------|---------|
| Pending | Waiting for the Organizer. |
| Verified | You are a **Verified CampusHub Member** and get a blue badge. |
| Rejected | The Organizer gave a reason. Fix your profile and press **Resubmit**. |
| Suspended | Access is limited; contact the Organizer. |

On **Profile** you will find **Edit Profile**, **Change Password** and **Verification Status**. You cannot edit your role, verification or account status.

## For students

### Find an event
1. Choose **Explore events** (menu) or **Events** (top bar).
2. Type in the search box, or filter by category, club, and *Upcoming / Past / All*.
3. Select an event to see the date, time, venue, deadline, seats left and description.

### Register and get your QR code
1. Open the event and press **Register for this event**.
2. You land on your **registration page** showing your **Registration ID** (for example `CH-2026-004-7K2QX`) and a **QR code**.
3. Find it again any time under **My registrations → View**.

You cannot register twice, after the deadline, when the event is full, or for an event that is not published. The page tells you which reason applies.

### On the day
Show your QR code on your phone (or printed) to the logistics team at the entrance. They scan it and you are checked in. If your screen is damaged, read out your Registration ID. Do not share your QR code with anyone.

### Ask the AI Event Assistant

> The assistant is unfinished and switched off by default. Set `AI_ASSISTANT_ENABLED=1` in `.env` to use it.

1. Open **AI Event Assistant** (or the "Ask the Event Assistant" box on an event page).
2. Choose the event and type a question, such as "When does the keynote start?"
3. The answer comes with its **source** (for example *AI-Summit-Official-Information.pdf, page 1*).
4. If the answer is not in the official information, the assistant says it **could not find it** and tells you who to ask. It never makes things up.

### Certificates, announcements, achievements, volunteering
- **Certificates**: appear after you attended an event and the organizer issued them. **PDF** downloads it; **Verify** opens the public check page.
- **Announcements**: messages from the Department and from organizers of events you joined.
- **Profile & achievements**: complete your profile to unlock *Profile Ready*. Other achievements unlock as you take part.
- **Volunteering**: open roles are listed with slots left. Press **Apply**, optionally add a message. The organizer approves or rejects; you see the status under *My applications*.
- **Participation history**: a timeline of everything you did.

### Give feedback
After an event you attended ends, you get a notification asking for feedback. Open it (or **Give feedback** on the registration) and rate four things from 1 to 5: content, speakers (or *No speakers*), venue and organisation, plus an optional comment. Feedback is anonymous to the organizers and final once sent. For most events you must give feedback before you can download the certificate; the certificate shows **Give feedback to download** until you do.

### Help & queries
Use **Help & queries** when something is wrong or unclear, for example a certificate you did not receive, a wrong attendance record or a question about an event. You can do this at any time, even before you are verified.

1. Press **New query**, write a subject, choose what it is about, optionally pick one of the events you registered for, and write your message. You may attach one image or PDF (up to 5 MB).
2. Your query gets a number such as `Q-2026-0042`. The Organizing Committee replies in the same conversation and you get a notification.
3. Statuses: **Open** (waiting for the organizers), **Answered** (they replied), **Resolved**. Replying to a resolved query reopens it.
4. **Report to the Department** if a reply is inappropriate or unfair. The Department can read every conversation.

The Department may **suspend** a conversation that turns inappropriate; nobody can add messages to it until it is restored, but you can still raise a different query. You can raise up to 5 new queries in 24 hours.

---

## For organizers

There is exactly one Organizer account, created and managed by the Department. Use **Change password** in the account menu; you may be asked to change a temporary password at first sign-in.

### Verify students
**Member verification** has tabs for Pending, Verified, Rejected and Suspended. Search by name, username or email and filter by department. Open a student to read their profile and history, then **Approve**, **Reject** (reason required, optionally ask for a correction), or **Suspend** (reason required). Every action asks for confirmation and is recorded with your name, the reason and the time.

### Manage the Logistics account
**Logistics account** shows its status and lets you change the username and email, set a new password, generate a temporary password, and activate or deactivate it. The Logistics team cannot verify students or touch any credentials.

### Complete an event and issue certificates
After a published event has started, open it and choose **Mark completed** (every session must be done or skipped). Then:
1. Open the **Attendance** tab. Each student's entries, exits, **time inside** and **percentage of the event** are listed. Time only counts between the event's start and end, and breaks are not counted.
2. Students who never scanned out are listed as **Exit missing**. Enter when they left and a short reason; it is saved in the audit log and marked *Entered later*.
3a. **Edit** (or **Add visit**) beside a student opens their attendance record. Each visit shows the check-in and check-out time and **who recorded each one** (for example *QR scan by the Logistics Team*). You can change any check-in or check-out time, **add a visit** the scanner missed (for example someone who came in by another door) or **remove** a mistaken scan. Every change needs a reason, is kept in the audit log and the event's **Activity** (the Department sees both), marks the visit *Edited*, and notifies the student. Times must be on the event day, not in the future, with the check-out after the check-in and no overlapping visits. Once a student's certificate is issued, their attendance is locked.
3. Open **Certificates** and press **Issue certificates to eligible attendees**. Only verified students who spent at least the event's **attendance needed** (75% by default, set in the event form) receive one. The message tells you how many did not qualify.
4. **Export CSV** on the Attendance tab downloads the full attendance record.

### Certificate types: participation and awards
After the event is completed, the **Certificates** tab has two parts:

- **Certificates of participation**: one button issues them to every verified student who met the attendance threshold.
- **Appreciation, merit and other awards**: you choose who gets them. The list shows everyone who registered or volunteered (volunteers first, with their role), their attendance and the certificates they already hold. Pick **Appreciation**, **Merit** or a **Custom award** (type its name, e.g. *Best Speaker Award*), say what it is **awarded for** (required for Merit, e.g. *securing First Prize*), tick the students and press **Issue to ticked students**. Awards do not depend on attendance time.

A student can hold one certificate of each type for an event (one per name for custom awards), so a winner can have both Participation and Merit. Every award is recorded in the event's **Activity**.

**Issued certificates** lists every certificate. **Revoke** one issued by mistake (a reason is required): the student is told, it can no longer be downloaded, and its verification page says **Certificate revoked**. You can then issue a correct one; it gets a new ID. Revoking a student's participation certificate also unlocks their attendance for correction.

### Design the certificate (optional)
The default CampusHub certificate needs no approval. To customise it, open **Certificates → Customise design**:
1. **Wording**: the title of the participation certificate (Participation, Achievement, Volunteering or a custom title). Under **Wording for awards** you can also change the title and text of Appreciation, Merit and custom awards; each has a **preview** link, the opening line and the text after the student's name. Only these placeholders work: `{student_name}`, `{event_title}`, `{event_date}`, `{venue}`, `{club}`.
2. **Look**: colour theme, a left and right logo, and optionally a background image instead of the border.
3. **Signatures** (up to 3): *Me*, *a Department member*, or *someone else* (for example the HOD or Principal: type the name and upload their signature image). Your own and Department members' signatures come from **My e-signature** in the menu.
4. **Preview saved design** opens a sample PDF. When it looks right, press **Save and submit for approval**. Every chosen signature must have an image first.

The Department approves the design (or asks for changes). Certificates cannot be issued with a custom design that was never approved. If you edit an approved design, certificates keep using the approved version until the Department approves the new one. The student's name, the certificate ID and the verification QR code are always on the certificate. Once certificates are issued, the design is locked and issued certificates never change.

### My e-signature (Organizer and the Department)
**My e-signature** in the menu: upload a photo of your signature on white paper (the white background is removed automatically) or a transparent PNG, up to 1 MB. It is stored privately and only appears inside certificate PDFs.

You can also assign approved volunteers to roles.

### Create an event
1. **Create event** → fill in title, description, category, club (optional), venue, date, start and end time, capacity, registration deadline, optional cover image.
2. Under **Schedule**, add the sessions of the day (start, end, title, optional speaker and room) with **Add session**. Sessions must fall within the event's time and must not overlap. If you leave it empty, one session covering the whole event is created when you submit.
3. Press **Save draft** to keep working later, or **Save and submit for approval**. The Department reviews the schedule with the proposal.
4. The deadline must be before the event starts. The form explains any problem next to the field.

### Schedule and progress
The event's **Schedule** tab shows every session, the progress bar and, on the event day, which session is running now.
- Before approval: edit the schedule in the event form.
- After approval: **Adjust times** changes the time, title, speaker or room of existing sessions straight away (the Department is notified). **Add or remove sessions** goes through **Request changes**, so the Department approves it.
- The event can be **marked completed only when every session is done or skipped**.

### Follow the approval
Open **My events → Manage**. The **Overview** tab shows the status:

| Status | What you can do |
|--------|-----------------|
| Draft | Edit, submit, or delete |
| Pending approval | Edit it (the Department reviews your latest version), wait, or withdraw it back to a draft |
| Approved | Press **Publish event** when ready (students can then see it), or **Request changes** |
| Published | Run the event, or **Request changes** |
| Rejected | Read the Department remarks, edit, and resubmit |
| Completed | Locked: the event can no longer be edited |

**Under review.** As soon as someone in the Department opens your proposal, you get a notification ("Your proposal ... is now under review by ...") and the event shows an **Under review** badge with their name and the time. The same happens for requested changes and certificate designs. You may still withdraw a proposal while it is under review; the reviewer is told.

**Activity tab.** Every step is listed there, newest first: submitted, opened for review, approved or rejected (with the remarks), published, completed, change requests, the certificate design and certificates issued. The Department sees the same list. When you open an event after the Department left remarks, the list records **Remarks read by the organizer**, so the Department knows you have seen them.

### Change an approved or published event
1. On the event page press **Request changes**, edit the details (venue, date, time, capacity, description and so on) and optionally add a reason for the Department.
2. Press **Send changes for approval**. **Nothing changes for students yet**: they keep seeing the current details.
3. The Overview tab shows **Changes awaiting Department approval** with a before/after table. You can **Edit** the pending request again or **Withdraw** it.
4. When the Department approves, only the changed details are updated. **Registrations, QR tickets, attendance, logistics tasks, volunteers and documents are all kept.** Registered students and the Logistics Team are notified. If the Department rejects, the event stays as it was and you see their remarks.
5. Every decided request is listed under **Change history**.

Rules: capacity cannot go below the number of students already registered, the date cannot be in the past, and the registration deadline must be before the event starts. Only one pending request per event.

### Venue clashes
If another submitted, approved or published event is booked at the same venue at an overlapping time on the same day, CampusHub shows a **Venue clash** warning when you save, on the event's Overview, and to the Department during review. It is a warning, not a block: choose another venue or time, or explain in your note. Venue names are compared ignoring capitals and extra spaces, so spell the venue the same way each time.

### Upload the official document (powers the AI)
**Documents & AI** tab → choose a PDF → **Upload**. Use a PDF with real text (not a photo of a page). The AI assistant answers student questions from it. The page tells you if no readable text was found.

### Registrations, volunteers, logistics, certificates, announcements
- **Registrations**: list of students, status, **Export CSV**, cancel a registration if needed.
- **Volunteers**: create roles with slots; **Approve** or **Reject** applications.
- **Logistics**: view and update the checklist (available once approved).
- **Certificates**: after the event, press **Issue certificates to attendees**. Only students who were checked in by QR receive one.
- **Announcements**: post a message for the event's students.
- **Analytics** (menu): registrations, attendance and seat-fill per event.

### Feedback
The **Feedback** tab of an event shows the overall rating, the average for content, speakers, venue and organisation, how the ratings are spread, the response rate and every comment, without names. Attendees are asked for feedback automatically when you mark the event completed. **Feedback before certificates** is on for new events: students must give feedback before they can download their certificate. Turn it off on the same tab if you prefer.

### Student queries
**Student queries** (menu) is the inbox for questions and complaints from students. The number beside it counts conversations with something new.

- Open a query to read it and **reply**; you may attach one image or PDF. When the query is about an event, the right-hand panel shows that student's registration, time inside and certificate for the event, so you can answer without searching.
- **Mark as resolved** when it is settled. You can only do this once you have answered the student's latest message; otherwise write your answer and press **Send and mark resolved**, which replies and closes the query in one step. A new reply from the student reopens it.
- Filter by status or category, or search by subject, query number or student name.
- **Report to the Department** if a student is abusive.

The Department reads every conversation. It can send a warning, or suspend a conversation, after which neither side can add messages until it is restored. Queries that wait more than 48 hours for your reply are shown to the Department as overdue.

---

## For the Logistics Team

### Prepare an event
1. **Dashboard** lists approved and published events with a **readiness bar**.
2. Open an event → **Checklist**. For each task set the person or team, **Status** (*Pending, In progress, Completed*), add notes, and press **Save**.
3. **Add a task** for anything extra. Readiness = completed tasks ÷ all tasks.

### Tick off sessions on the event day
Open the event: **Session progress** lists the schedule. From the day of the event (published events only), press **Start** when a session begins, **Done** when it ends, or **Skip** if it is cancelled. **Undo** puts a session back if you pressed the wrong button. CampusHub records the actual start and end times, so the organizer and the Department see planned versus actual, and sessions starting late or running over are flagged.

### Scan QR codes at the door (entry and exit)
1. Open the event and press **Open QR scanner** (only published events).
2. Choose **Entry** for people coming in or **Exit** for people leaving. Scan **every** exit, including short breaks: certificates depend on the time each student spends inside.
3. Press **Start scanning** and allow camera access. Hold the student's QR code in view.
4. The result box shows the **student's photo** (or initials). Check it matches the person in front of you, then:
   - **Green, Checked in** / **Welcome back**: let them in.
   - **Blue, Checked out**: shows their time inside so far.
   - **Amber, Already inside**: they were scanned in and never out. If they are leaving, switch to Exit.
   - **Amber, Not inside**: an exit scan for someone who is not in. If they are coming in, switch to Entry.
   - **Amber, Just checked in**: an exit scan within 2 minutes of entering, usually an accidental double scan. Nothing was recorded.
   - **Amber, Wrong event** or **Red, Invalid QR code**: as before; use **Manual entry** with the Registration ID if needed.
5. **Inside now** at the top shows how many people are in the venue.

> The camera needs a secure page (HTTPS) or `localhost`. If the camera will not open, use manual entry.

---

## For the Department

**Organizer account** (menu) is where the Department views the Organizer's status, changes the username and email, sets a new password, generates a temporary password, and activates or deactivates the account. The Department does not need to verify students. The Department may also mark events completed.

1. **Dashboard**: pending proposals, events awaiting publication, published events, overall attendance, logistics readiness.
2. **Event proposals** → **Review**: read the details, supporting documents and the organizer's earlier events.
3. Decide on the right-hand panel:
   - **Approve event**: creates the logistics checklist and notifies the organizer.
   - **Reject with remarks**: remarks are required, so the organizer knows what to fix.
   - A **Venue clash** warning appears if another event is booked at the same venue and time.
3a. **Changes to live events** (also under **Event proposals**): when the organizer edits an approved or published event, review the before/after table and the organizer's reason, then **Approve and apply** or **Reject with remarks**. Approval updates only those details; registrations and QR tickets are kept and registered students are notified.
3b. **Certificate designs** (also under **Event proposals**): open the design, check the preview PDF and every signature. Signatures marked *uploaded by organizer* belong to people outside CampusHub (HOD, Principal): approve only if they agreed to sign. **Approve design** or **Request changes** with remarks.
4. **Monitor events**: every event with registered, attended and readiness. Open **Report** for the live **schedule and progress** (planned versus actual times, late or overrunning sessions), participants and the checklist; **Print report** makes a paper copy. **Edit schedule** lets the Department adjusts, add or remove sessions of a live event directly; the organizer is notified.
4a. **Activity**: the review page of a proposal, change request or certificate design and the event **Report** all end with the event's activity list. Opening something that is waiting for your decision records "opened for review" under your name and notifies the Organizer, once per submission however often you open it. Your decisions and remarks are recorded and sent to the Organizer, and the list shows when the Organizer has read your remarks.
4a1. **Certificates**: the event **Report** lists every certificate issued, with its type. You can revoke one too, with a reason.
4a2. **Feedback**: the event **Report** includes the feedback results, and for you each comment shows the student's name (the Organizer sees them anonymously).
4b. **Student queries**: every conversation between a student and the Organizing Committee. You read them; you do not reply. The top of the page shows how many are waiting, how many have gone unanswered for more than 48 hours, how many are reported and the average time to the first reply. Open a conversation to:
   - **Send a warning** to the student, the Organizing Committee or both (a reason is required).
   - **Suspend conversation**: it becomes read-only for both sides. Tick the box to show them your reason; otherwise they are only told it was suspended. **Restore conversation** reopens it.
   - **Report reviewed, no action needed** clears a report.
   - **Block new queries** stops a student who misuses queries from raising new ones; their existing conversations stay open. The panel shows how often each person has been reported, warned and suspended.
   Nothing in a conversation can be deleted, and every moderation step is kept in its history.
5. **Announcements**: publish to everyone, students, organizers or the logistics team, optionally tied to an event.
6. **Clubs & activity**: published events and attendance for each club.

---

## Troubleshooting

| Problem | What to do |
|---------|-----------|
| "Access denied" | Your role does not include that page. Use the menu. |
| I cannot register | Read the message: deadline passed, event full, or not published. |
| QR camera will not start | Allow camera permission; use HTTPS or `localhost`; or use manual entry. |
| Assistant says it could not find the answer | The organizer has not published that detail. Ask them directly. |
| Forgot password (student) | Choose **Forgot password** on the login page and enter your email. If an account exists you receive a link that works once and expires (default 1 hour). |
| Forgot password (Organizer, Logistics, Department) | The Department resets the Organizer's password, the Organizer resets the Logistics password. Department accounts are reset by the institution's IT contact (command line). |
| "Verification required" | You are not verified yet. Complete your profile and wait for the Organizer, or resubmit if rejected. |
