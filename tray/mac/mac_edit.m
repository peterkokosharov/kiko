/* SPDX-License-Identifier: MIT
 * Author: Peter Kokosharov <peter.kokosharov@gmail.com>
 * AI models: claude-sonnet-5-5
 *
 * mac_edit.m - the macOS "Edit models" window (Objective-C, ARC).  An NSGridView with one row per model: an Enabled
 * check box (NSButton), the name, a Roles button (the drop-down field: the selected roles as text, primary first,
 * a small arrow) whose click opens a transient NSPopover listing ALL classes as check boxes.  The popover stays open
 * while several are ticked, closes on a click outside or Esc (transient behaviour) and on Enter (key equivalent).
 * All rules (at least one role, primary, dirty state, save plan, put-back) live in the common core (kt_edit.c); this
 * file only renders the kt_edit getters and reports clicks through kt_events.
 * UNVERIFIED: written without a Mac and never compiled (compiled in CI / at home).  Main thread only.
 */
#import <Cocoa/Cocoa.h>

#include "kt_edit.h"
#include "mac_internal.h"

static const kt_events *g_ev;

/* ---------------------------------------------------------------- popover content: Enter closes */

@interface KTRolesContent : NSView
@property (weak) NSPopover *popover;
@end

@implementation KTRolesContent
- (BOOL)performKeyEquivalent:(NSEvent *)event
{
    NSString *c = event.charactersIgnoringModifiers;
    if (c.length == 1 && ([c characterAtIndex:0] == '\r' || [c characterAtIndex:0] == 0x03)) {   /* Return / Enter */
        [self.popover close];
        return YES;
    }
    return [super performKeyEquivalent:event];
}
@end

/* ---------------------------------------------------------------- the window */

@interface KTEdit : NSObject <NSWindowDelegate>
@property (strong) NSWindow *window;
@property (strong) NSTextField *status;
@property (strong) NSScrollView *scroll;
@property (strong) NSGridView *grid;
@property (strong) NSButton *save, *cancel, *refresh;
@property (strong) NSMutableArray<NSButton *> *enabled;
@property (strong) NSMutableArray<NSTextField *> *names, *statuses, *contexts, *maxouts;
@property (strong) NSMutableArray<NSButton *> *roles;
@property (copy) NSString *sig;
/* snapshot of the last show: the kt_edit pointer is only valid during that call */
@property (strong) NSMutableArray<NSString *> *classes;
@property (strong) NSMutableArray<NSArray<NSNumber *> *> *has;   /* [row][class] */
@property (strong) NSMutableArray<NSNumber *> *primary;          /* [row] */
/* the open roles popover */
@property (strong) NSPopover *popover;
@property (strong) NSMutableArray<NSButton *> *popChecks;
@property (assign) NSInteger popRow;
@end

static KTEdit *g_edit;

static NSString *ks(const char *s)
{
    NSString *r = s ? [NSString stringWithUTF8String:s] : nil;
    return r ?: @"";
}

@implementation KTEdit

- (void)buildWindow
{
    self.window = [[NSWindow alloc] initWithContentRect:NSMakeRect(0, 0, 860, 460)
                                              styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskClosable
                                                         | NSWindowStyleMaskResizable | NSWindowStyleMaskMiniaturizable
                                                backing:NSBackingStoreBuffered defer:NO];
    self.window.releasedWhenClosed = NO;
    self.window.delegate = self;
    self.window.title = @"kiko - Edit models";
    [self.window center];

    NSView *root = self.window.contentView;
    CGFloat m = 12, w = 860 - 2 * m;
    self.status = [NSTextField labelWithString:@""];
    self.status.frame = NSMakeRect(m, 460 - m - 22, w, 22);
    self.status.autoresizingMask = NSViewWidthSizable | NSViewMinYMargin;
    self.status.selectable = YES;
    [root addSubview:self.status];

    self.scroll = [[NSScrollView alloc] initWithFrame:NSMakeRect(m, m + 30 + 8, w, 460 - 2 * m - 22 - 30 - 16)];
    self.scroll.hasVerticalScroller = YES;
    self.scroll.autohidesScrollers = YES;
    self.scroll.borderType = NSBezelBorder;
    self.scroll.autoresizingMask = NSViewWidthSizable | NSViewHeightSizable;
    [root addSubview:self.scroll];

    self.save = [NSButton buttonWithTitle:@"Save changes" target:self action:@selector(onSave:)];
    self.cancel = [NSButton buttonWithTitle:@"Cancel" target:self action:@selector(onCancel:)];
    self.refresh = [NSButton buttonWithTitle:@"Refresh" target:self action:@selector(onRefresh:)];
    CGFloat x = m;
    for (NSButton *b in @[self.save, self.cancel, self.refresh]) {
        b.frame = NSMakeRect(x, m, b == self.save ? 130 : 100, 30);
        b.autoresizingMask = NSViewMaxXMargin | NSViewMaxYMargin;
        [root addSubview:b];
        x += b.frame.size.width + 8;
    }
}

- (NSTextField *)cell
{
    NSTextField *t = [NSTextField labelWithString:@""];
    t.lineBreakMode = NSLineBreakByTruncatingTail;
    return t;
}

- (void)buildGrid:(NSInteger)nrows classes:(NSInteger)ncls
{
    (void)ncls;
    NSMutableArray *rows = [NSMutableArray array];
    NSMutableArray *heads = [NSMutableArray array];
    for (NSString *h in @[@"Enabled", @"Name", @"Roles", @"Status", @"Context", @"Max out"]) {
        NSTextField *l = [NSTextField labelWithString:h];
        l.font = [NSFont boldSystemFontOfSize:NSFont.systemFontSize];
        [heads addObject:l];
    }
    [rows addObject:heads];
    self.enabled = [NSMutableArray array];
    self.names = [NSMutableArray array];
    self.statuses = [NSMutableArray array];
    self.contexts = [NSMutableArray array];
    self.maxouts = [NSMutableArray array];
    self.roles = [NSMutableArray array];
    for (NSInteger r = 0; r < nrows; r++) {
        NSButton *cb = [NSButton checkboxWithTitle:@"" target:self action:@selector(onEnabled:)];
        cb.tag = r;
        NSButton *rb = [NSButton buttonWithTitle:@"" target:self action:@selector(onRoles:)];
        rb.tag = r;
        rb.bezelStyle = NSBezelStyleRounded;
        rb.alignment = NSTextAlignmentLeft;
        NSTextField *nm = [self cell], *st = [self cell], *cx = [self cell], *mx = [self cell];
        [self.enabled addObject:cb];
        [self.roles addObject:rb];
        [self.names addObject:nm];
        [self.statuses addObject:st];
        [self.contexts addObject:cx];
        [self.maxouts addObject:mx];
        [rows addObject:@[cb, nm, rb, st, cx, mx]];
    }
    self.grid = [NSGridView gridViewWithViews:rows];
    self.grid.columnSpacing = 14;
    self.grid.rowSpacing = 8;
    [self.grid columnAtIndex:2].width = 300;
    self.scroll.documentView = self.grid;
    [self.grid setFrameSize:self.grid.fittingSize];
}

- (void)closePopover
{
    if (self.popover) { [self.popover close]; self.popover = nil; self.popChecks = nil; }
}

- (void)syncPopover
{
    if (!self.popover || self.popRow < 0 || self.popRow >= (NSInteger)self.has.count) return;
    NSArray<NSNumber *> *h = self.has[(NSUInteger)self.popRow];
    NSInteger prim = self.primary[(NSUInteger)self.popRow].integerValue;
    for (NSUInteger c = 0; c < self.popChecks.count && c < self.classes.count; c++) {
        NSString *t = self.classes[c];
        if ((NSInteger)c == prim) t = [t stringByAppendingString:@"  (primary)"];
        self.popChecks[c].title = t;
        self.popChecks[c].state = (c < h.count && h[c].boolValue) ? NSControlStateValueOn : NSControlStateValueOff;
    }
}

- (void)showEdit:(const kt_edit *)e focus:(int)focus
{
    NSInteger nrows = kt_edit_nmodels(e), ncls = kt_edit_nclasses(e);
    BOOL busy = kt_edit_busy(e) != 0;
    BOOL created = NO;
    if (!self.window) { [self buildWindow]; created = YES; }

    /* snapshot */
    self.classes = [NSMutableArray array];
    for (NSInteger c = 0; c < ncls; c++) [self.classes addObject:ks(kt_edit_class_name(e, (int)c))];
    self.has = [NSMutableArray array];
    self.primary = [NSMutableArray array];
    for (NSInteger r = 0; r < nrows; r++) {
        NSMutableArray<NSNumber *> *h = [NSMutableArray array];
        NSInteger prim = -1;
        for (NSInteger c = 0; c < ncls; c++) {
            [h addObject:@(kt_edit_has_role(e, (int)r, (int)c) ? YES : NO)];
            if (kt_edit_is_primary(e, (int)r, (int)c)) prim = c;
        }
        [self.has addObject:h];
        [self.primary addObject:@(prim)];
    }

    NSMutableString *sig = [NSMutableString string];
    for (NSInteger r = 0; r < nrows; r++) [sig appendFormat:@"%@\n", ks(kt_edit_model_name(e, (int)r))];
    [sig appendString:@"--\n"];
    for (NSString *c in self.classes) [sig appendFormat:@"%@\n", c];
    if (![sig isEqualToString:self.sig ?: @""] || !self.grid) {
        [self closePopover];
        [self buildGrid:nrows classes:ncls];
        self.sig = sig;
    }
    for (NSInteger r = 0; r < nrows; r++) {
        NSUInteger i = (NSUInteger)r;
        self.enabled[i].state = kt_edit_enabled(e, (int)r) ? NSControlStateValueOn : NSControlStateValueOff;
        self.names[i].stringValue = [ks(kt_edit_model_name(e, (int)r))
                                     stringByAppendingString:kt_edit_row_dirty(e, (int)r) ? @" *" : @""];
        self.roles[i].title = [ks(kt_edit_roles_text(e, (int)r)) stringByAppendingString:@"  ▾"];
        self.statuses[i].stringValue = ks(kt_edit_model_status(e, (int)r));
        self.contexts[i].stringValue = ks(kt_edit_model_context(e, (int)r));
        self.maxouts[i].stringValue = ks(kt_edit_model_maxout(e, (int)r));
        self.enabled[i].enabled = !busy;
        self.roles[i].enabled = !busy;
    }
    self.status.stringValue = ks(kt_edit_status(e));
    self.save.enabled = !busy;
    self.cancel.enabled = !busy;
    self.refresh.enabled = !busy;
    if (busy) [self closePopover]; else [self syncPopover];   /* a refusal puts the check box back */

    if (created || focus) {
        if (self.window.isMiniaturized) [self.window deminiaturize:nil];
        [self.window makeKeyAndOrderFront:nil];
        [NSApp activateIgnoringOtherApps:YES];
    }
}

- (void)onEnabled:(NSButton *)b
{
    if (g_ev && g_ev->on_edit_enabled) g_ev->on_edit_enabled(g_ev->ctx, (int)b.tag, b.state == NSControlStateValueOn ? 1 : 0);
}

- (void)onRoleBox:(NSButton *)b
{
    NSInteger cls = b.tag;
    if (g_ev && g_ev->on_edit_role)
        g_ev->on_edit_role(g_ev->ctx, (int)self.popRow, (int)cls, b.state == NSControlStateValueOn ? 1 : 0);
}

- (void)onRoles:(NSButton *)b
{
    NSInteger row = b.tag;
    if (row < 0 || row >= (NSInteger)self.roles.count || self.classes.count == 0) return;
    [self closePopover];
    self.popRow = row;
    KTRolesContent *content = [[KTRolesContent alloc] initWithFrame:NSZeroRect];
    NSStackView *stack = [NSStackView stackViewWithViews:@[]];
    stack.orientation = NSUserInterfaceLayoutOrientationVertical;
    stack.alignment = NSLayoutAttributeLeading;
    stack.spacing = 6;
    stack.edgeInsets = NSEdgeInsetsMake(10, 12, 10, 12);
    self.popChecks = [NSMutableArray array];
    for (NSUInteger c = 0; c < self.classes.count; c++) {
        NSButton *cb = [NSButton checkboxWithTitle:self.classes[c] target:self action:@selector(onRoleBox:)];
        cb.tag = (NSInteger)c;
        [stack addArrangedSubview:cb];
        [self.popChecks addObject:cb];
    }
    stack.translatesAutoresizingMaskIntoConstraints = NO;
    [content addSubview:stack];
    [NSLayoutConstraint activateConstraints:@[
        [stack.leadingAnchor constraintEqualToAnchor:content.leadingAnchor],
        [stack.trailingAnchor constraintEqualToAnchor:content.trailingAnchor],
        [stack.topAnchor constraintEqualToAnchor:content.topAnchor],
        [stack.bottomAnchor constraintEqualToAnchor:content.bottomAnchor],
    ]];
    [content layoutSubtreeIfNeeded];
    content.frame = NSMakeRect(0, 0, MAX(stack.fittingSize.width, 200), stack.fittingSize.height);
    NSViewController *vc = [[NSViewController alloc] init];
    vc.view = content;
    NSPopover *pop = [[NSPopover alloc] init];
    pop.contentViewController = vc;
    pop.behavior = NSPopoverBehaviorTransient;   /* a click outside and Esc close it; ticking a box does not */
    pop.animates = NO;
    content.popover = pop;
    self.popover = pop;
    [self syncPopover];
    [pop showRelativeToRect:b.bounds ofView:b preferredEdge:NSRectEdgeMaxY];
}

- (void)onSave:(id)sender { (void)sender; if (g_ev && g_ev->on_edit_save) g_ev->on_edit_save(g_ev->ctx); }
- (void)onCancel:(id)sender { (void)sender; if (g_ev && g_ev->on_edit_cancel) g_ev->on_edit_cancel(g_ev->ctx); }
- (void)onRefresh:(id)sender
{
    (void)sender;
    if (g_ev && g_ev->on_dialog_button) g_ev->on_dialog_button(g_ev->ctx, "models", "refresh");
}

- (void)windowWillClose:(NSNotification *)n
{
    (void)n;
    [self closePopover];
    self.window.delegate = nil;
    self.grid = nil;
    self.sig = nil;
    self.window = nil;
    if (g_ev && g_ev->on_edit_closed) g_ev->on_edit_closed(g_ev->ctx);
}
@end

/* ---------------------------------------------------------------- API (mac_internal.h) */

void mac_edit_set_events(const kt_events *events) { g_ev = events; }

void mac_edit_show(const kt_edit *e, int focus)
{
    if (!g_edit) g_edit = [[KTEdit alloc] init];
    [g_edit showEdit:e focus:focus];
}

void mac_edit_close(void)
{
    if (g_edit && g_edit.window) [g_edit.window close];
    g_edit = nil;
}
