"""Rule-based intent router for chat text."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable


INTENT_KEYWORDS: dict[str, tuple[str, ...]] = {
    "cancel": (
        "cancel",
        "cancellation",
        "call off",
        "can't make",
        "cannot make",
        "drop appointment",
        "remove appointment",
    ),
    "reschedule": (
        "reschedule",
        "move my appointment",
        "move appointment",
        "change time",
        "change date",
        "postpone",
        "push back",
        "rebook",
    ),
    "schedule": (
        "schedule",
        "book",
        "set up",
        "setup",
        "arrange",
        "new appointment",
        "make an appointment",
    ),
}

NEGATION_AWARE_INTENTS = {"cancel", "reschedule", "schedule"}
IMPLIED_CANCEL_KEYWORDS = {"can't make", "cannot make"}
IMPLIED_INTENT_KEYWORDS = {
    "cancel": IMPLIED_CANCEL_KEYWORDS,
    "schedule": {"new appointment", "make an appointment"},
}
APOSTROPHE_TRANSLATION = str.maketrans(
    {
        "`": "'",
        "\u00b4": "'",
        "\u2018": "'",
        "\u2019": "'",
        "\u201b": "'",
        "\u02bc": "'",
        "\u2032": "'",
        "\uff07": "'",
    }
)
NEGATION_GAP_TOKEN_PATTERN = r"[a-z0-9']+(?:[.-][a-z0-9']+)*(?:\.)?,?"
NEGATION_DELEGATED_GAP_TOKEN_NO_COMMA_PATTERN = (
    r"(?!(?:to|but|however|instead|yet|please)\b)"
    r"(?:(?:mr|mrs|ms|dr)\.|[a-z0-9']+(?:[.-][a-z0-9']+)*)"
)
NEGATION_DELEGATED_GAP_TOKEN_PATTERN = (
    rf"{NEGATION_DELEGATED_GAP_TOKEN_NO_COMMA_PATTERN},?"
)
NEGATION_SAME_CLAUSE_GAP_TOKEN_NO_COMMA_PATTERN = (
    r"(?!(?:to|but|however|instead|yet|please)\b)"
    r"[a-z0-9']+(?:[.-][a-z0-9']+)*"
)
NEGATION_SAME_CLAUSE_GAP_TOKEN_PATTERN = (
    rf"{NEGATION_SAME_CLAUSE_GAP_TOKEN_NO_COMMA_PATTERN},?"
)
NEGATION_EMPHASIS_PATTERN = (
    r"(?:\s*,?\s*(?:ever|"
    r"under\s+(?:any|no)\s+circumstances?(?!\w)|"
    r"in\s+no\s+circumstances?(?!\w)|"
    # "not/don't/never on any account" is the same refusal as "on no account"
    # ("Don't on any account cancel", "I won't, on any account, cancel").
    # Bare "on any account" means "in any case" and stays affirmative, so
    # "any" lives only in this emphasis, not in the standalone idiom.
    # "upon no account" is not this alternative.
    r"on\s+(?:no|any)\s+account(?!\w)|"
    # "not/don't/never by any means" is the same refusal as "by no means".
    # Bare "by any means" and "by all means" mean "using any method" /
    # "certainly" and stay affirmative. Not "by any manner of means" and
    # not "by any stretch of the imagination": "means" must be the next word.
    r"by\s+(?:no|any)\s+means(?!\w)|"
    # "not/don't/never by any chance" is a refusal ("Don't by any chance
    # cancel", "I won't, by any chance, cancel", "I'm not by any chance
    # going to cancel"). Bare "by any chance" means "perhaps" and stays
    # affirmative ("By any chance, please cancel", "Please cancel by any
    # chance"). Not "by no chance" and not "by some chance": those are not
    # this emphasis ("By no chance should you cancel" stays executable).
    # Not "by any means". Not inversion ("Not by any chance should you
    # cancel"). "chance" must be the next word.
    r"by\s+any\s+chance(?!\w)|"
    # "not/don't/never so much as" is a refusal ("Don't so much as cancel",
    # "I won't, so much as, cancel", "I'm not so much as going to cancel",
    # "I don't want to so much as cancel"). Bare "so much as" means "even"
    # and stays affirmative ("So much as, please cancel", "If you so much
    # as cancel"). Not "so much" without "as" ("Not so much, please cancel",
    # "Don't so much cancel"). Not the comparative "not so much X as Y"
    # (a word between "much" and "as"). Not ability ("I'm not so much as
    # able to cancel", "I can't so much as cancel"). Not inversion ("Not
    # so much as should you cancel"). "as" must be the next word.
    r"so\s+much\s+as(?!\w)|"
    r"by\s+no\s+manner\s+of\s+means(?!\w)|"
    r"by\s+no\s+stretch\s+of\s+the\s+imagination(?!\w)|"
    r"in\s+no\s+way(?:\s*,\s*|\s+)shape\s*,?\s*(?:or|and|nor)\s+form(?!\w)|"
    r"in\s+no\s+way(?!\w)|"
    r"(?:under|on)\s+no\s+conditions?(?!\w)|"
    r"in\s+no\s+event(?!\w)|"
    r"in\s+no\s+case(?!\w)|"
    r"at\s+no\s+time(?!\w)|"
    r"at\s+no\s+point\s+(?:in|of)\s+time(?!\w)|"
    r"at\s+no\s+point(?!\w)|"
    r"at\s+no\s+stage(?!\w)|"
    r"on\s+no\s+occasion(?!\w)|"
    r"(?:on|under)\s+no\s+terms(?!\w)|"
    r"(?:on|under)\s+no\s+grounds(?!\w)|"
    r"(?:on|under)\s+no\s+pretext(?!\w)|"
    r"(?:on|under)\s+no\s+preten[sc]e(?!\w)|"
    r"(?:on|under)\s+no\s+consideration(?!\w)|"
    r"in\s+no\s+respect(?!\w)|"
    r"in\s+no\s+sense(?!\w)|"
    r"in\s+no\s+manner(?!\w)|"
    r"in\s+no\s+wise(?!\w)|"
    r"in\s+no\s+form\s*,?\s*(?:or|and|nor)\s+fashion(?!\w)|"
    r"in\s+no\s+fashion(?!\w)|"
    r"in\s+no\s+degree(?!\w)|"
    r"to\s+no\s+extent(?!\w)|"
    r"for\s+no\s+reason(?!\w)|"
    # "not/don't/never for the world" is a refusal ("Don't for the world
    # cancel", "I would not for the world cancel", "I won't, for the world,
    # cancel", "I'm not for the world going to cancel"). Bare "for the world"
    # stays affirmative ("For the world, please cancel", "Please cancel for
    # the world", "I will cancel for the world"). A comma after the idiom is
    # an aside ("Not for the world, please cancel", "Don't for the world,
    # please cancel"). Not "for all the world" and not "for the worldwide".
    # Not ability ("I can't for the world cancel", "I'm not for the world
    # able to cancel"). Not inversion ("Not for the world would I cancel"),
    # which is a separate scan. "world" must be the next word.
    r"for\s+the\s+world(?!\w)|"
    # "not/don't/never for a moment" is a refusal ("Don't for a moment
    # cancel", "I would not for a moment cancel", "I won't, for a moment,
    # cancel", "I'm not for a moment going to cancel"). Bare "for a moment"
    # stays affirmative ("For a moment, please cancel", "Please cancel for
    # a moment", "I will cancel for a moment", "I will for a moment
    # cancel"). Do not suffix-scan this idiom: clause-final "cancel for a
    # moment" is a brief cancel, not a prohibition. A comma after the idiom
    # is an aside ("Not for a moment, please cancel", "Don't for a moment,
    # please cancel"). Not "for one moment", not "for a single moment",
    # not "for a momentary", and not "for a momentous". Not "not the
    # moment". Not ability ("I can't for a moment cancel", "I'm not for a
    # moment able to cancel"). Not inversion ("Not for a moment would I
    # cancel"), which is a separate scan. "moment" must be the next word.
    r"for\s+a\s+moment(?!\w)|"
    # "not/don't/never on your life" and "on my life" are the refusal
    # ("Don't on your life cancel", "I would not on my life cancel",
    # "I won't, on your life, cancel", "I'm not on your life going to
    # cancel"). Bare "on your life" / "on my life" is an oath and stays
    # affirmative ("On your life, please cancel", "Please cancel on your
    # life", "I will cancel on my life"). A comma after the idiom is an
    # aside ("Not on your life, please cancel", "Don't on your life,
    # please cancel"). Not "on his/her/their/our life", not "on your
    # sweet life", not "on your lives", and not "on your lifetime" /
    # "lifeline". Not ability ("I can't on your life cancel"). Not
    # inversion ("Not on your life would I cancel"), which is a separate
    # scan. Do not suffix-scan: "Cancel on your life" and "I will cancel,
    # not on your life" stay on the earlier keyword. "life" must be the
    # next word. Do not fast-reject on bare "life".
    r"on\s+(?:your|my)\s+life(?!\w)|"
    # "not/don't/never in a million years" is a refusal ("Don't in a
    # million years cancel", "I would not in a million years cancel",
    # "I won't, in a million years, cancel", "I'm not in a million years
    # going to cancel"). Bare "in a million years" is a far-future span
    # and stays affirmative ("In a million years, please cancel", "Please
    # cancel in a million years", "I will cancel in a million years").
    # Do not suffix-scan: clause-final "cancel in a million years" is a
    # far-future cancel, not a prohibition. A comma after the idiom is an
    # aside ("Not in a million years, please cancel", "Don't in a million
    # years, please cancel"). Not "in a thousand/hundred/billion years",
    # not "in one million years", and not "for a million years". Not
    # ability ("I can't in a million years cancel"). Not inversion ("Not
    # in a million years would I cancel"), which is a separate scan.
    # "years" must be the next word. Do not fast-reject on bare "years"
    # or bare "million".
    r"in\s+a\s+million\s+years(?!\w)|"
    # "not/don't/never in this lifetime" is a refusal ("Don't in this
    # lifetime cancel", "I would not in this lifetime cancel", "I won't,
    # in this lifetime, cancel", "I'm not in this lifetime going to
    # cancel"). Bare "in this lifetime" is a time span and stays
    # affirmative ("In this lifetime, please cancel", "Please cancel in
    # this lifetime", "I will cancel in this lifetime"). Do not
    # suffix-scan: clause-final "cancel in this lifetime" is a cancel
    # during this life, not a prohibition. A comma after the idiom is an
    # aside ("Not in this lifetime, please cancel", "Don't in this
    # lifetime, please cancel"). Not "in my/your/our/his/her/their
    # lifetime", not "in a lifetime", not "in one lifetime", not "in the
    # lifetime", not "for this lifetime", and not "in this life". Not
    # ability ("I can't in this lifetime cancel"). Not inversion ("Not
    # in this lifetime would I cancel"), which is a separate scan.
    # "lifetime" must be the next word. Do not fast-reject on bare
    # "lifetime" or bare "life".
    r"in\s+this\s+lifetime(?!\w)|"
    # "not/don't/never for a second" is a refusal ("Don't for a second
    # cancel", "I would not for a second cancel", "I won't, for a second,
    # cancel", "I'm not for a second going to cancel"). Bare "for a second"
    # stays affirmative ("For a second, please cancel", "Please cancel for
    # a second", "I will cancel for a second", "I will for a second
    # cancel"). Do not suffix-scan this idiom: clause-final "cancel for a
    # second" is a brief cancel, not a prohibition. A comma after the idiom
    # is an aside ("Not for a second, please cancel", "Don't for a second,
    # please cancel"). Not "for one second", not "for a single second",
    # not "for a minute", and not "for a secondary" / "for a secondment".
    # Not ability ("I can't for a second cancel", "I'm not for a second
    # able to cancel"). Not inversion ("Not for a second would I cancel"),
    # which is a separate scan. An extra word after "second" ("of silence",
    # "time") does not attach. "second" must be the next word. Do not
    # fast-reject on bare "second".
    r"for\s+a\s+second(?!\w)|"
    # "not/don't/never for love or money" is a refusal ("Don't for love or
    # money cancel", "I would not for love or money cancel", "I won't, for
    # love or money, cancel", "I'm not for love or money going to cancel").
    # Bare "for love or money" stays affirmative ("For love or money, please
    # cancel", "Please cancel for love or money", "I will cancel for love or
    # money", "I will for love or money cancel"). Do not suffix-scan: clause-
    # final "cancel for love or money" is an inducement, not a prohibition.
    # A comma after the idiom is an aside ("Not for love or money, please
    # cancel", "Don't for love or money, please cancel"). Not "for love" or
    # "for money" alone, not "for love nor/and money", not "for love or for
    # money", and not "for the love or money". Not "lovely", "monetary", or
    # "moneyed". Not ability ("I can't for love or money cancel"). Not
    # inversion ("Not for love or money would I cancel"), which is a separate
    # scan. An extra word after "money" does not attach. "money" must be the
    # next word. Do not fast-reject on bare "love" or bare "money".
    r"for\s+love\s+or\s+money(?!\w)|"
    # "not/don't/never for a minute" is a refusal ("Don't for a minute
    # cancel", "I would not for a minute cancel", "I won't, for a minute,
    # cancel", "I'm not for a minute going to cancel"). Bare "for a minute"
    # stays affirmative ("For a minute, please cancel", "Please cancel for
    # a minute", "I will cancel for a minute", "I will for a minute
    # cancel"). Do not suffix-scan this idiom: clause-final "cancel for a
    # minute" is a brief cancel, not a prohibition. A comma after the idiom
    # is an aside ("Not for a minute, please cancel", "Don't for a minute,
    # please cancel"). Not "for one minute", not "for a single minute",
    # not "for just a minute", not "for the minute", not "in a minute",
    # and not "for a minutes" / "for a minutely". Not "for a second" and
    # not "for a moment": those are separate scans. Not ability ("I can't
    # for a minute cancel", "I'm not for a minute able to cancel"). Not
    # inversion ("Not for a minute would I cancel"), which is a separate
    # scan. An extra word after "minute" ("of silence", "'s sake") does
    # not attach. "minute" must be the next word. Do not fast-reject on
    # bare "minute".
    r"for\s+a\s+minute(?!\w)|"
    # "not/don't/never on my watch" is a refusal ("Don't on my watch
    # cancel", "I would not on my watch cancel", "I won't, on my watch,
    # cancel", "I'm not on my watch going to cancel"). Bare "on my watch"
    # is a shift and stays affirmative ("On my watch, please cancel",
    # "Please cancel on my watch", "I will cancel on my watch", "I will
    # on my watch cancel"). Do not suffix-scan this idiom: clause-final
    # "cancel on my watch" is a cancel during the shift, not a
    # prohibition. A comma after the idiom is an aside ("Not on my watch,
    # please cancel", "Don't on my watch, please cancel"). Not "on your
    # watch", not "on our/his/her/their watch", not "on the/a/this watch",
    # not "on my night watch", and not "on my watches" / "watchful" /
    # "watchdog" / "watchman". Not "in my watch" and not "for my watch".
    # Not ability ("I can't on my watch cancel", "I'm not on my watch
    # able to cancel"). Not inversion ("Not on my watch would I cancel"),
    # which is a separate scan. An extra word after "watch" ("tonight",
    # "'s sake") does not attach. "watch" must be the next word. Do not
    # fast-reject on bare "watch".
    r"on\s+my\s+watch(?!\w)|"
    # "not/don't/never for all the tea in China" is a refusal ("Don't for
    # all the tea in China cancel", "I would not for all the tea in China
    # cancel", "I won't, for all the tea in China, cancel", "I'm not for
    # all the tea in China going to cancel"). Bare "for all the tea in
    # China" stays affirmative ("For all the tea in China, please cancel",
    # "Please cancel for all the tea in China", "I will cancel for all the
    # tea in China", "I will for all the tea in China cancel"). Do not
    # suffix-scan: clause-final "cancel for all the tea in China" is an
    # inducement, not a prohibition. A comma after the idiom is an aside
    # ("Not for all the tea in China, please cancel", "Don't for all the
    # tea in China, please cancel"). Not "for all the tea" without "in
    # China", not "for all of the tea in China", not "for all tea in
    # China", not "for the tea in China", not "for all the teas in China",
    # not "for all the tea of China", not "for all the coffee in China",
    # and not "in all the tea in China". Not "Chinese", "Chinatown", or
    # "Chinaware". Not ability ("I can't for all the tea in China
    # cancel"). Not inversion ("Not for all the tea in China would I
    # cancel"), which is a separate scan. An extra word after "China"
    # ("tonight", "'s sake") does not attach. "China" must be the next
    # word. Do not fast-reject on bare "tea" or bare "China".
    r"for\s+all\s+the\s+tea\s+in\s+china(?!\w)|"
    # "not/don't/never by a long shot" is a refusal ("Don't by a long shot
    # cancel", "I would not by a long shot cancel", "I won't, by a long
    # shot, cancel", "I'm not by a long shot going to cancel"). Bare "by a
    # long shot" stays affirmative ("By a long shot, please cancel",
    # "Please cancel by a long shot", "I will cancel by a long shot", "I
    # will by a long shot cancel"). Do not suffix-scan: clause-final
    # "cancel by a long shot" is a margin, not a prohibition. A comma after
    # the idiom is an aside ("Not by a long shot, please cancel", "Don't by
    # a long shot, please cancel"). Not "by the long shot", not "by a
    # longer shot", not "by a very long shot", not "by long shot", not "by
    # a longshot", not "by a short shot", and not "in/for a long shot".
    # Not "shots", "shotgun", or "shotput". Not ability ("I can't by a long
    # shot cancel"). Not inversion ("Not by a long shot would I cancel"),
    # which is a separate scan. An extra word after "shot" ("tonight",
    # "'s sake") does not attach. "shot" must be the next word. Do not
    # fast-reject on bare "shot" or bare "long".
    r"by\s+a\s+long\s+shot(?!\w)|"
    # "not/don't/never in your wildest dreams" and "in my wildest dreams"
    # are a refusal ("Don't in your wildest dreams cancel", "I would not
    # in my wildest dreams cancel", "I won't, in your wildest dreams,
    # cancel", "I'm not in my wildest dreams going to cancel"). Bare "in
    # your wildest dreams" / "in my wildest dreams" stays affirmative
    # ("In your wildest dreams, please cancel", "Please cancel in my
    # wildest dreams", "I will cancel in your wildest dreams", "I will in
    # my wildest dreams cancel"). Do not suffix-scan: clause-final
    # "cancel in your wildest dreams" is not a prohibition. A comma after
    # the idiom is an aside ("Not in your wildest dreams, please cancel",
    # "Don't in my wildest dreams, please cancel"). Not "in our/his/her/
    # their wildest dreams", not "in the/a wildest dreams", not "in your
    # wildest dream", not "in your wild dreams", not "in your very
    # wildest dreams", and not "for/on your wildest dreams". Not
    # "dreamscape" or "dreamsicle". Not ability ("I can't in your
    # wildest dreams cancel"). Not inversion ("Not in your wildest dreams
    # would I cancel"), which is a separate scan. An extra word after
    # "dreams" ("tonight", "'s sake") does not attach. "dreams" must be
    # the next word. Do not fast-reject on bare "dream", bare "dreams",
    # or bare "wildest".
    r"in\s+(?:your|my)\s+wildest\s+dreams(?!\w)|"
    r"for\s+any\s+reason|i\s+repeat|"
    # "not/don't/never in the least" and "in the slightest" are the same
    # degree refusal as "at all" ("Don't in the least cancel", "I'm not in
    # the slightest going to cancel", "I'm not in the least bit going to
    # cancel"). Bare "in the least" means nothing by itself, so it stays
    # affirmative ("In the least, please cancel"). Not "at least" or "at
    # the least" ("Please at least cancel"). Not "the least" without "in"
    # ("I have not the least desire to cancel"). Optional "bit" is only
    # that word. Not "for a moment".
    r"in\s+the\s+(?:least|slightest)(?!\w)(?:\s+bit(?!\w))?|"
    # "at all" after a negation or a copied idiom ("don't at all cancel",
    # "don't under no circumstances at all cancel"). Not "at all costs" and
    # not "at all events": a following word still has to be a real bridge.
    r"at\s+all(?!\w))\s*,?)*"
)
# Hedge/intensifier adverbs that commonly sit between a negation and an intent
# bridge ("don't really want to cancel", "don't want to at all cancel",
# "don't want to in the least cancel") without changing refusal meaning.
# "at all" is the two-word intensifier. It is not "at all costs" or "at all
# events", and it must not match the "all" inside "allowed" / "allocation".
# "in the least" / "in the slightest" (optional "bit") are the same trailing
# intensifier. Not "at least", not "at the least", and not "the least"
# without "in". "by any chance" is that same trailing intensifier ("don't
# want to by any chance cancel"). Not "by no chance", not "by some chance",
# and not "by any means". "so much as" is that same trailing intensifier
# ("don't want to so much as cancel"). Not "so much" without "as", and not
# the comparative "not so much X as Y". "for the world" is that same trailing
# intensifier ("don't want to for the world cancel"). Not "for all the world"
# and not "for the worldwide". Bare "for the world" is not a refusal.
# "for a moment" is that same trailing intensifier ("don't want to for a
# moment cancel"). Not "for one moment", not "for a single moment", and not
# clause-final "cancel for a moment". Bare "for a moment" is not a refusal.
# "on your life" / "on my life" is that same trailing intensifier ("don't
# want to on your life cancel"). Not "on his/her/their life", not "on your
# sweet life", and not clause-final "cancel on your life". Bare "on your
# life" is an oath, not a refusal. Do not fast-reject on bare "life".
# "in a million years" is that same trailing intensifier ("don't want to
# in a million years cancel"). Not "in a thousand/hundred/billion years",
# not "in one million years", and not clause-final "cancel in a million
# years". Bare "in a million years" is a far-future span, not a refusal.
# Do not fast-reject on bare "years" or bare "million".
# "in this lifetime" is that same trailing intensifier ("don't want to
# in this lifetime cancel"). Not "in my/your/our/his/her/their lifetime",
# not "in a/one/the lifetime", not "for this lifetime", not "in this
# life", and not clause-final "cancel in this lifetime". Bare "in this
# lifetime" is a time span, not a refusal. Do not fast-reject on bare
# "lifetime" or bare "life".
# "for a second" is that same trailing intensifier ("don't want to for a
# second cancel"). Not "for one second", not "for a single second", not
# "for a minute", and not clause-final "cancel for a second". Bare "for a
# second" is not a refusal. An extra word after "second" does not attach.
# Do not fast-reject on bare "second".
# "for love or money" is that same trailing intensifier ("don't want to
# for love or money cancel"). Not "for love" or "for money" alone, not
# "for love nor/and money", not "for love or for money", and not
# clause-final "cancel for love or money". Bare "for love or money" is an
# inducement, not a refusal. An extra word after "money" does not attach.
# Do not fast-reject on bare "love" or bare "money".
# "for a minute" is that same trailing intensifier ("don't want to for a
# minute cancel"). Not "for one minute", not "for a single minute", not
# "for just a minute", not "for the minute", not "in a minute", and not
# clause-final "cancel for a minute". Bare "for a minute" is not a
# refusal. An extra word after "minute" does not attach. Do not
# fast-reject on bare "minute".
# "on my watch" is that same trailing intensifier ("don't want to on my
# watch cancel"). Not "on your/our/his/her/their watch", not "on the
# watch", not "on my night watch", and not clause-final "cancel on my
# watch". Bare "on my watch" is a shift, not a refusal. An extra word
# after "watch" does not attach. Do not fast-reject on bare "watch".
# "for all the tea in China" is that same trailing intensifier ("don't
# want to for all the tea in China cancel"). Not "for all the tea"
# without "in China", not "for all of the tea in China", not "for all
# the teas in China", and not clause-final "cancel for all the tea in
# China". Bare "for all the tea in China" is an inducement, not a
# refusal. An extra word after "China" does not attach. Do not
# fast-reject on bare "tea" or bare "China".
# "by a long shot" is that same trailing intensifier ("don't want to by
# a long shot cancel"). Not "by the long shot", not "by a longer shot",
# not "by a very long shot", not "by long shot", not "by a longshot",
# and not clause-final "cancel by a long shot". Bare "by a long shot"
# is a margin, not a refusal. An extra word after "shot" does not
# attach. Do not fast-reject on bare "shot" or bare "long".
# "in your wildest dreams" / "in my wildest dreams" is that same trailing
# intensifier ("don't want to in your wildest dreams cancel"). Not "in
# our/his/her/their wildest dreams", not "in the wildest dreams", not
# "in your wildest dream", not "in your wild dreams", and not
# clause-final "cancel in your wildest dreams". Bare "in your wildest
# dreams" is not a refusal. An extra word after "dreams" does not
# attach. Do not fast-reject on bare "dream", bare "dreams", or bare
# "wildest".
NEGATION_ADVERB_PATTERN = (
    r"(?:really|actually|even|particularly|currently|also|still|always|"
    r"just|quite|truly|simply|honestly|especially|generally|normally|"
    r"usually|necessarily|exactly|literally|"
    r"in\s+the\s+(?:least|slightest)(?!\w)(?:\s+bit(?!\w))?|"
    r"by\s+any\s+chance(?!\w)|"
    r"so\s+much\s+as(?!\w)|"
    r"for\s+the\s+world(?!\w)|"
    r"for\s+a\s+moment(?!\w)|"
    r"on\s+(?:your|my)\s+life(?!\w)|"
    r"in\s+a\s+million\s+years(?!\w)|"
    r"in\s+this\s+lifetime(?!\w)|"
    r"for\s+a\s+second(?!\w)|"
    r"for\s+love\s+or\s+money(?!\w)|"
    r"for\s+a\s+minute(?!\w)|"
    r"on\s+my\s+watch(?!\w)|"
    r"for\s+all\s+the\s+tea\s+in\s+china(?!\w)|"
    r"by\s+a\s+long\s+shot(?!\w)|"
    r"in\s+(?:your|my)\s+wildest\s+dreams(?!\w)|"
    r"at\s+all(?!\w))"
)
# Same hedges after an already-matched bridge ("going to really cancel",
# "gonna really have them cancel"). Keep these inside matched bridges so a
# bare adverb after negation ("Please don't actually cancel") does not gain a
# new no-bridge match.
NEGATION_TRAILING_ADVERB_PATTERN = rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}"
# Whole-token auxiliaries that may sit between a negation and an already
# recognized intent-bridge or delegated verb ("don't be asking them to cancel",
# "haven't been going to cancel"). Keep these bounded so "been able to cancel"
# stays a help request rather than a refusal.
NEGATION_BE_AUXILIARY_PATTERN = r"(?:be|been)"
# Optional be/been plus trailing hedges ("gonna be really asking",
# "going to really be having them cancel").
NEGATION_OPTIONAL_BE_WITH_ADVERBS_PATTERN = (
    rf"(?:\s+{NEGATION_BE_AUXILIARY_PATTERN}{NEGATION_TRAILING_ADVERB_PATTERN})?"
)
# "needn't" is the written contraction of already-handled "need not" /
# "don't need to". "shan't" is the written contraction of already-handled
# "shall not". "oughtn't" is the written contraction of already-handled
# "ought not". "daren't" is the written contraction of already-handled
# "dare not". "mayn't" is the written contraction of already-handled
# "may not". "mightn't" is the written contraction of already-handled
# "might not". Mixed "I needn't wait, please cancel" / "I shan't wait,
# please cancel" / "I oughtn't wait, please cancel" / "I daren't wait,
# please cancel" / "I mayn't wait, please cancel" / "I mightn't wait,
# please cancel" must stay executable.
NEGATION_PREFIX_PATTERN = (
    r"(?:do\s+not|don't|dont|donot|doesn't|doesnt|won't|wont|"
    r"shouldn't|shouldnt|mustn't|mustnt|needn't|neednt|shan't|shant|"
    r"oughtn't|oughtnt|daren't|darent|mayn't|maynt|mightn't|mightnt|"
    r"wouldn't|wouldnt|couldn't|couldnt|"
    r"didn't|didnt|wasn't|wasnt|weren't|werent|"
    r"haven't|havent|hadn't|hadnt|hasn't|hasnt|"
    r"isn't|isnt|aren't|arent|"
    r"ain't|aint|"
    r"not|never|no\s+longer)(?:\s+ever\b)?"
    rf"{NEGATION_EMPHASIS_PATTERN}"
)
# "Don't you dare cancel" / "I wouldn't dare cancel" / "Never dare to cancel"
# put "dare" between the negation and the action, so the plain gap never
# reaches the keyword. "How dare you cancel" is the same rebuke with the
# subject after "dare". "I dare to cancel" and "I dare you to cancel" have
# no negation and stay executable. A comma after the idiom ("Don't you dare,
# please cancel" / "How dare you, please cancel") stays executable. Do not
# match the "dare" inside "daren't". Scan only when "dare" occurs; do not
# add "dare" to the hot-path gap.
DARE_REFUSAL_ADVERB_PATTERN = rf"(?:{NEGATION_ADVERB_PATTERN}|ever)(?!\w)"
DARE_REFUSAL_HEAD_PATTERN = (
    rf"(?:"
    rf"{NEGATION_PREFIX_PATTERN}"
    rf"(?:\s+{DARE_REFUSAL_ADVERB_PATTERN}){{0,2}}"
    rf"\s+(?:you(?!\w)(?:\s+{DARE_REFUSAL_ADVERB_PATTERN}){{0,2}}\s+)?"
    rf"dare(?!\w)"
    rf"|how\s+dare(?!\w)\s+"
    rf"(?:you|they|he|she|we|i|anyone|someone|everybody|everyone)(?!\w)"
    rf"(?:\s+{DARE_REFUSAL_ADVERB_PATTERN}){{0,2}}"
    rf")"
    rf"(?:\s+{DARE_REFUSAL_ADVERB_PATTERN}){{0,2}}"
    rf"(?:\s+(?:to|and)(?:\s+{DARE_REFUSAL_ADVERB_PATTERN}){{0,2}})?"
    # Em dash normalizes to a comma ("how dare you—cancel"). The comma is
    # part of the rebuke, not a new clause. "please" still cannot be crossed.
    r"(?:\s*,)?"
)
# Standalone "under no circumstances <action>" is itself a refusal. Singular
# "under no circumstance", "in no circumstances", "on no account",
# "by no means", "by no manner of means", "by no stretch of the imagination",
# "in no way", "under/on no condition(s)", "in no event",
# "in no case", "at no time", "at no point", "at no stage", "on no occasion",
# and plural
# "on/under no terms", "on/under no grounds", singular "on/under no
# pretext", singular "on/under no pretense" / "on/under no pretence",
# singular "on/under no consideration", singular "in no respect",
# singular "in no sense", singular "in no manner", singular "in no
# wise", singular "in no fashion", singular "in no degree", and singular
# "to no extent" are the same prohibition.
# Both pretense spellings are required: "pretense" is not a substring of
# "pretence". The same phrases after don't/never
# match via NEGATION_EMPHASIS_PATTERN. Do not
# add these idioms to NEGATION_PREFIX_PATTERN: that would invert "Under no
# circumstances I refuse to cancel" into an executable cancel, the same way
# "Don't refuse to cancel" must stay executable. "Don't on any account" and
# "don't by any means" are refusals through NEGATION_EMPHASIS, not through
# this prefix: bare "on any account", "by any means", and "by all means"
# stay affirmative. "Don't in the least" and "don't in the slightest" are
# refusals through NEGATION_EMPHASIS as well, not through this prefix.
# Bare "in the least", "in the slightest", "at least", and "at the least"
# stay affirmative. Do not treat "under any
# circumstances", "by any means", "by all means", "in any way", "under/on any
# condition", "in no condition", "in any event", "in any case", "at any time",
# "at any point", "at any stage", "on any occasion", "on/under any terms",
# "on/under any grounds", "on/under any pretext", "on/under any pretense",
# "on/under any pretence", "on/under any consideration", "in any
# respect", "in any sense", "in any manner", "in any wise", "in any
# fashion", "in any degree", "to any extent", "by any manner of means", or
# "by any stretch of the imagination" as this prefix.
# "In no condition" is inability, not this
# prohibition. "Under/on any condition", "in any event", "in any case", "at any
# time", "at any point", "at any stage", "on any occasion", "on/under any terms",
# "on/under any grounds", "on/under any pretext", "on/under any pretense",
# "on/under any pretence", and "on/under any consideration" stay affirmative,
# including after don't/never. "In the
# event", bare "no event", "in the case", "in case", bare "no case", "in no
# time", "at the time", "at this time", "at one time", bare "no time", "at the
# point", "at this point", "at that point", "at one point", "at some point",
# bare "no point", "on the occasion", "on this occasion", "on that occasion",
# "on one occasion", "on some occasion", "in no occasion", bare "no occasion",
# singular "on/under no term", "in no terms", "on the terms", "on these terms",
# bare "no terms", singular "on/under no ground", "in no grounds", "on the
# grounds", "on these grounds", "by no grounds", bare "no grounds", plural
# "on/under no pretexts", "in no pretext", "by no pretext", "for no
# pretext", "under the pretext", "on this pretext", bare "no pretext",
# plural "on/under no pretenses" / "on/under no pretences", "in no
# pretense", "in no pretence", "by no pretense", "by no pretence", "for no
# pretense", "for no pretence", "under the pretense", "under the pretence",
# "on this pretense", "on this pretence", and bare "no pretense" / "no
# pretence", plural "on/under no considerations", "in no consideration",
# "by no consideration", "for no consideration", "with no consideration",
# "under consideration", "under the consideration", "on consideration",
# "on this consideration", and bare "no consideration" are not this
# prohibition. Singular "in no respect" is the same prohibition as "in no
# way", including clause-final "cancel in no respect". Not plural
# "respects". Not "in any respect", "in this respect", "in a respect", or
# "on/under/by/for no respect". Bare "no respect" and bare "respect"
# ("with respect", "in this respect") are not this idiom. Singular "in no
# sense" is the same prohibition, including clause-final "cancel in no
# sense". Not plural "senses". Not "in any sense", "in this sense", "in a
# sense", "in some sense", "in the sense", or "on/under/by/for no sense".
# "In a sense" and "in this sense" are not refusals. "It makes no sense,
# please cancel" is not this prohibition. Do not fast-reject on bare
# "sense" ("makes sense", "common sense", "nonsense"). Singular "in no
# manner" is the same prohibition, including clause-final "cancel in no
# manner". Not plural "manners". Not "in any manner", "in this manner",
# "in a manner", "in the manner", or "on/under/by/for no manner". "In a
# manner" and "in this manner" are not refusals. Do not fast-reject on
# bare "manner" ("in a manner", "in this manner", "manners"). Singular
# "in no wise" is the same prohibition, including clause-final "cancel in
# no wise". Not "wiser" or "wises". Not "in any wise", "in this wise",
# "in a wise", or "on/under/by/for no wise". "Otherwise", "likewise",
# "unwise", and "no wiser" are not this idiom. Do not fast-reject on bare
# "wise" ("otherwise", "likewise", "unwise"). Singular "in no fashion" is
# the same prohibition, including clause-final "cancel in no fashion". Not
# plural "fashions". Not "fashionable". Not "in any fashion", "in this
# fashion", "in a fashion", "in the fashion", or "on/under/by/for no
# fashion". "In a fashion" and "in this fashion" are not refusals. Do not
# fast-reject on bare "fashion" ("fashionable", "old-fashioned", "in a
# fashion", "in this fashion"). "no fashionable" contains "no fashion";
# the pattern keeps a word boundary. "In no form or fashion", "in no form
# and fashion", and "in no form nor fashion" are the same prohibition as
# "in no fashion", including inversion ("should you"), don't/never
# emphasis, and clause-final "cancel in no form or fashion". The
# continuation is only or/and/nor plus "fashion", with an optional comma,
# and only on "in no form". Not bare "in no form". Not plural "forms" or
# "fashions". Not "fashionable". Not "in any form or/and/nor fashion",
# "not in any form or fashion", "in no fashion or form", or "in no way,
# shape, or fashion" (that list stays frozen on "form"). "In no form or
# fashion, please cancel" is an aside. "In no form or fashion I will
# cancel" and "In no form or fashion can I cancel" stay executable
# because the subject-first form and can/could are not inversion
# auxiliaries. Fast reject is "no form", not bare "form". "no formal",
# "no format", "no formula", and "no formation" contain "no form"; the
# pattern still requires or/and/nor fashion. Do not add this idiom to
# NEGATION_PREFIX_PATTERN. "By no manner of means" is the same
# prohibition as "by no means", including clause-final "cancel by no
# manner of means". Not plural "manners". Not "by no manner" without
# "of means". Not "by any manner of means". Not "in/on/under/for no
# manner of means". "By no manner of means, please cancel" is an aside.
# "By no manner of means can I cancel" stays executable because can/could
# are not inversion auxiliaries. Do not fast-reject beyond the existing
# "no manner" marker. "By no stretch of the imagination" is the same
# prohibition, including clause-final "cancel by no stretch of the
# imagination". The gap "of the imagination" is required. Not bare "by no
# stretch". Not plural "stretches". Not "stretching". Not "by no stretch of
# imagination" without "the". Not "by no stretch of my imagination". Not
# "by any stretch of the imagination". Not "in/on/under/for no stretch of
# the imagination". "By no stretch of the imagination, please cancel" is an
# aside. "By no stretch of the imagination can I cancel" stays executable
# because can/could are not inversion auxiliaries. Fast reject is "no
# stretch", not bare "stretch" and not the full phrase. "At no point in
# time" and "at no point of time" are the same prohibition as "at no
# point", including inversion ("should you"), don't/never emphasis, and
# clause-final "cancel at no point in time" / "cancel at no point of
# time". The continuation is only the frozen "in time" or "of time", and
# only on "at no point". It is not a wider shared gap: "in the process"
# and "whatsoever" still do not reach the action. Not plural "points" or
# "times". Not "at any/this/that/some/one point in time" and not
# "at any/this/that/some/one point of time". "At this point in time" and
# "at this point of time" mean now. "At no point in time, please cancel"
# and "At no point of time, please cancel" are asides. "At no point of
# time I will cancel" and "At no point of time can I cancel" stay
# executable because the subject-first form and can/could are not
# inversion auxiliaries. Fast reject stays "no point". Do not fast-reject
# on bare "point" or bare "time". "In no time" means very soon and is not
# this continuation.
# Singular "at no stage" is the same prohibition as "at no point", including
# clause-final
# "cancel at no stage". Not plural "stages". Not "at any stage", "at this
# stage", "at the stage", "at one stage", "at some stage", "at that stage",
# or "in/on/under/by/for no stage". "At this stage" means now. "At no
# stage, please cancel" is an aside. "At no stage I will cancel" and "At
# no stage can I cancel" stay executable because the subject-first form
# and can/could are not inversion auxiliaries. Fast reject is "no stage",
# not bare "stage". "no stages" contains "no stage"; the pattern keeps a
# word boundary. Do not add "for no stage" to the suffix scan. Singular
# "in no degree" is the same prohibition as "in no fashion", including
# clause-final "cancel in no degree". Not plural "degrees". Not "in any
# degree", "in some degree", "in a degree", "to some degree", "to a
# degree", "to no degree", or "on/by/for no degree". "To some degree" and
# "to a degree" mean partly. "In no degree, please cancel" is an aside.
# "In no degree I will cancel" and "In no degree can I cancel" stay
# executable because the subject-first form and can/could are not inversion
# auxiliaries. Fast reject is "no degree", not bare "degree". "no degrees"
# contains "no degree"; the pattern keeps a word boundary. Do not add "for
# no degree" to the suffix scan. Singular "to no extent" is the same
# prohibition as "in no degree", including clause-final "cancel to no
# extent". Not plural "extents". Not "to any extent", "to some extent",
# "to an extent", "to the extent", or "in/on/by/for no extent". "To some
# extent" and "to an extent" mean partly. "To no extent, please cancel" is
# an aside. "To no extent I will cancel" and "To no extent can I cancel"
# stay executable because the subject-first form and can/could are not
# inversion auxiliaries. Fast reject is "no extent", not bare "extent".
# "no extents" contains "no extent"; the pattern keeps a word boundary. Do
# not add "for no extent" to the suffix scan. "In no way, shape, or form",
# "in no way, shape, and form", and "in no way, shape, nor form" are the
# same prohibition as "in no way", including inversion ("should you"),
# don't/never emphasis, and clause-final "cancel in no way, shape, and
# form" / "cancel in no way, shape, nor form". The continuation is only
# the frozen list "shape" plus or/and/nor plus "form", with commas
# optional, and only on "in no way". It is not a wider shared gap: "of
# the process", "whatsoever", and a bare "shape" still do not reach the
# action. Not plural "ways", "shapes", or "forms". Not "in no shape",
# "in no shape or form", "in no shape and form", "in no shape nor form",
# "in any way, shape, or form", "in any way, shape, and form", "not in
# any way, shape, or form", "not in any way, shape, and form", or bare
# "no way, shape, or form" / "no way, shape, and form" / "no way, shape,
# nor form". "In no way, shape, and form, please cancel" and "In no way,
# shape, nor form, please cancel" are asides. "In no way, shape, and form
# I will cancel" and "In no way, shape, and form can I cancel" stay
# executable because the subject-first form and can/could are not
# inversion auxiliaries. Do not
# fold "in no measure" without excluding "in no small measure". Do not fold "under no
# obligation" ("cancel under no obligation" is cancel-while-not-obligated)
# or "on no basis" into this scan. Do not fold "in no shape" ("I'm in no
# shape" is physical condition). Do not fold "on no score". "Under consideration" means the matter is being reviewed.
# "On consideration" means after thinking it over. "In no time" means very soon. "At this point" means now,
# "at that point" means then, and "at some point" means eventually. "On this
# occasion" / "on that occasion" mean this time / that time. The idiom is
# singular "event"/"case"/"time"/"point"/"stage"/"occasion"/"pretext"/
# "pretense"/"pretence"/"consideration"/"respect"/"sense"/"manner"/"wise"/
# "fashion"/"degree"/"extent" and plural "terms"/"grounds", not "events",
# "cases", "times", "points", "stages", "occasions", "pretexts",
# "pretenses", "pretences", "considerations", "respects", "senses",
# "manners", "wises", "wiser", "fashions", "fashionable", "degrees",
# "extents", "term", or "ground". Clause-final
# "cancel on no pretext", "cancel on no pretense" / "cancel under no
# pretence", and "cancel under no consideration" / "cancel on no
# consideration" are prohibitions, same as "cancel on no grounds",
# "cancel on no terms", and "cancel on no account". Do not add
# "for no reason" here. Clause-final "cancel for no reason" and parenthetical
# "I will, for no reason, cancel" are affirmative cancels, so that idiom must
# not use the suffix scan. Do not add "for no pretext", "for no pretense",
# "for no pretence", or "for no consideration" either. "For no pretext
# cancel", "cancel for no pretext", "For no pretense cancel", "cancel for no
# pretense" / "cancel for no pretence", "For no consideration cancel", and
# "cancel for no consideration" are manner, like clause-final "for no
# reason", and stay affirmative. Do not fold "on no basis" into this scan:
# "cancel on no basis" is cancel-without-a-basis.
# "Over my dead body" and "over our dead bodies" are the speaker's refusal
# ("Over my dead body will I cancel", "Over my dead body cancel", "Cancel
# over my dead body", "I will cancel my appointment over my dead body",
# "Over our dead bodies will we cancel"). The idiom is the prohibition, so
# it stays in this scan and not in NEGATION_PREFIX_PATTERN. Not "over your
# dead body", "over his/her/their dead body", or "over the/a dead body":
# "I will cancel over your dead body" is an affirmative threat. Subject-first
# "Over my dead body I will cancel" and "can"/"could" stay executable, same
# as the other idioms. A comma plus please is an aside ("Over my dead body,
# please cancel"). "Over my dead body forget to cancel" stays executable.
# Do not fast-reject on bare "dead" ("deadline") or bare "body".
# Inversion auxiliaries cover "should you" / "will I" / "do I" / "am I", not
# "can"/"could". Extra subject tokens stop before "not" so "do not forget to
# cancel" stays executable. "Don't go and cancel" uses the go-and/come-and
# bridge in the shared gap, not this prefix.
# Trailing comma belongs to the idiom ("circumstances, cancel"). Do not eat the
# following space; the action keyword still needs a whitespace boundary.
UNDER_NO_CIRCUMSTANCES_IDIOM_PATTERN = (
    r"(?:(?:under|in)\s+no\s+circumstances?|on\s+no\s+account|"
    r"by\s+no\s+means|by\s+no\s+manner\s+of\s+means|"
    r"by\s+no\s+stretch\s+of\s+the\s+imagination|"
    r"in\s+no\s+way(?:\s*,\s*|\s+)shape\s*,?\s*(?:or|and|nor)\s+form|in\s+no\s+way|"
    r"(?:under|on)\s+no\s+conditions?|"
    r"in\s+no\s+event|in\s+no\s+case|"
    r"at\s+no\s+time|at\s+no\s+point\s+(?:in|of)\s+time|at\s+no\s+point|at\s+no\s+stage|on\s+no\s+occasion|"
    r"(?:on|under)\s+no\s+terms|"
    r"(?:on|under)\s+no\s+grounds|"
    r"(?:on|under)\s+no\s+pretext|"
    r"(?:on|under)\s+no\s+preten[sc]e|"
    r"(?:on|under)\s+no\s+consideration|"
    r"in\s+no\s+respect|in\s+no\s+sense|in\s+no\s+manner|in\s+no\s+wise|"
    r"in\s+no\s+form\s*,?\s*(?:or|and|nor)\s+fashion|in\s+no\s+fashion|"
    r"in\s+no\s+degree|to\s+no\s+extent|"
    r"over\s+my\s+dead\s+body|over\s+our\s+dead\s+bodies)(?!\w)"
    # "under no circumstances at all should you cancel". The intensifier sits
    # on the idiom, before inversion. Not "whatsoever". Not "at all events"
    # or "at all costs": those leave a following word the inversion does not
    # cross. Clause-final "cancel under no circumstances at all" is still a
    # prohibition. "in no time at all" is not this idiom.
    r"(?:\s+at\s+all(?!\w))?"
    r"(?:\s*,)?"
)
UNDER_NO_CIRCUMSTANCES_SUBJECT_PATTERN = (
    r"(?:anyone|someone|everybody|everyone|their|they|this|that|she|you|"
    r"your|our|his|her|the|we|he|it|an|my|i|a)(?!\w)"
)
UNDER_NO_CIRCUMSTANCES_SUBJECT_TOKEN_PATTERN = (
    r"(?!(?:to|but|however|instead|yet|please|not)\b)"
    r"[a-z0-9']+(?:[.-][a-z0-9']+)*"
)
UNDER_NO_CIRCUMSTANCES_INVERSION_PATTERN = (
    r"(?:\s+(?:should|would|will|shall|must|do|does|did|am|is|are|was|were)"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_PATTERN}"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_TOKEN_PATTERN}){{0,3}})?)?"
)
UNDER_NO_CIRCUMSTANCES_PREFIX_PATTERN = (
    rf"{UNDER_NO_CIRCUMSTANCES_IDIOM_PATTERN}"
    rf"{UNDER_NO_CIRCUMSTANCES_INVERSION_PATTERN}"
    r"(?:\s+ever\b)?"
    rf"{NEGATION_EMPHASIS_PATTERN}"
)
# Speech-act refusals: the verb itself is the negation ("I refuse to cancel",
# "I forbid you to cancel"), so these must not be added to
# NEGATION_PREFIX_PATTERN. "Don't refuse to cancel" / "Don't forbid them to
# cancel" / "I cannot refuse to cancel" / "You are not forbidden to cancel" /
# "I don't think I should refuse to cancel" invert the speech act and stay
# executable, same as "do not forget to cancel". Longer inflections are
# listed first so "refusing" / "forbidding" do not stick on the shorter
# alternative. "forbade" is not a substring of "forbid", so both the marker
# and the verb list keep it. Forbid takes an object ("forbid you to",
# "forbidden from the cancellation"); refuse/decline stay verb-then-to so
# "I refuse you to cancel" is unchanged. Object tokens stop before not, so
# "I forbid you not to cancel" stays on the existing "not to cancel" path.
# "God forbid you cancel" / "Heaven forbid that we should cancel" have no
# "to". A comma before please ("God forbid, please cancel", "I forbid, please
# cancel") does not cross please. "forbidding weather" and "the forbidden
# city" are not followed by to/from or an action noun.
SPEECH_ACT_REFUSAL_VERB_PATTERN = (
    r"(?:forbidding|forbids|forbade|forbidden|forbid|"
    r"refusing|refuses|refused|refuse|"
    r"declining|declines|declined|decline)"
)
SPEECH_ACT_FORBID_VERB_PATTERN = (
    r"(?:forbidding|forbids|forbade|forbidden|forbid)"
)
SPEECH_ACT_FORBID_OBJECT_TOKEN_PATTERN = (
    r"(?!(?:to|from|but|however|instead|yet|please|not)\b)"
    r"(?:(?:mr|mrs|ms|dr)\.|[a-z0-9']+(?:[.-][a-z0-9']+)*)"
)
SPEECH_ACT_GOD_FORBID_HEAD_PATTERN = (
    r"(?:god|heaven)\s+forbids?(?!\w)"
    r"(?:\s+that(?!\w))?"
    r"(?:\s+(?:you|they|them|he|she|we|i|me|us|him|her|it|anyone|someone|"
    r"somebody|everybody|everyone)(?!\w))?"
    r"(?:\s+(?:should|would|will|shall|must)(?!\w))?"
    r"(?:\s*,)?"
)
SPEECH_ACT_REFUSAL_PREFIX_PATTERN = (
    rf"(?:{SPEECH_ACT_GOD_FORBID_HEAD_PATTERN}"
    rf"|{SPEECH_ACT_FORBID_VERB_PATTERN}"
    rf"(?:\s+{SPEECH_ACT_FORBID_OBJECT_TOKEN_PATTERN}){{0,6}}"
    rf"(?:\s*,\s*|\s+)(?:to|from)\b"
    rf"|{SPEECH_ACT_REFUSAL_VERB_PATTERN}(?:\s*,\s*|\s+)to\b)"
)
SPEECH_ACT_REFUSAL_SUBJECT_PRONOUN_PATTERN = r"(?:you|we|they|he|she|i)"
# Noun-object speech acts ("I refuse the cancellation", "I decline a
# cancellation") have no "to", so the infinitive prefix above misses them and
# the action noun stays live. Keep the object to an optional determiner plus
# the action keyword. An open gap would treat "I refuse, please cancel" as a
# refusal. Inverted "Don't refuse the cancellation" still stays executable
# because the verb itself is negated. Do not add these verbs to
# NEGATION_PREFIX_PATTERN.
SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN = (
    r"(?:a|an|any|another|the|this|that|my|our|your|his|her|their)"
)
# Noun refusals after "no" / "not any" / contracted "haven't/hasn't/hadn't any"
# / "isn't/aren't/wasn't/weren't any". "wish(es)" is the noun counterpart of
# already-covered "desire(s)" so "I have no wish to cancel" matches the same
# way "I have no desire to cancel" already does. "I haven't any wish/plans
# to cancel" is the written contraction of already-handled "I have not any
# ...". "There aren't any plans to cancel" / "There isn't any wish to cancel"
# is the same contraction of already-handled "There are not any ..." /
# "There is not any ...". Keep this to-taking/for-noun only; mixed
# "I have no wish Tuesday, please cancel" / "I haven't any wish Tuesday,
# please cancel" / "There aren't any plans Tuesday, please cancel" must stay
# executable.
NO_INTENT_NOUN_PATTERN = (
    r"(?:plans?|intentions?|intents?|desires?|wish(?:es)?|need|needs?|reason|reasons?)"
)
NO_INTENT_NOUN_DETERMINER_PATTERN = (
    r"(?:no|not\s+any|(?:have|has|had|is|are|was|were)n(?:o)?'?t\s+any)"
)
DIRECT_OBJECT_NEGATION_VERB_PATTERN = (
    r"(?:want|wants|wanted|need|needs|needed|wish|wishes|wished|"
    r"desire|desires|desired)"
)
DIRECT_OBJECT_ARTICLE_PATTERN = r"(?:a|an|any|another|the)"
# Determiners allowed after "go ahead/through with" so "with the cancellation"
# attaches while "with Tuesday, please cancel" stays a mixed-message action.
GO_AHEAD_DETERMINER_PATTERN = (
    rf"(?:{DIRECT_OBJECT_ARTICLE_PATTERN}|my|our|your|his|her|their|this|that)"
)
# "go and <action>" / "come and <action>" are the same proceed-to-action idiom
# as "go ahead and <action>" ("Don't go and cancel", "Please don't come and
# cancel", "Under no circumstances go and cancel"). Require an immediate "and"
# so "don't go, please cancel", "don't go, and cancel", and "don't come
# Tuesday, please cancel" stay mixed-message actions. Do not match
# going/coming, and do not add a generic "and" after other verbs
# ("don't look and cancel" / "don't want and cancel" stay executable).
GO_AND_COME_AND_PATTERN = r"(?:go|come)(?!\w)\s+and"
# Verbs that take a "to <action>" complement. Shared by the generic to-path and
# by nested "VERB to try and" / "VERB to go ahead/through with" so hoping/looking
# and the rest of this set attach the same way going/want/plan/intend already do.
# Do not add a generic "and" after these verbs; "look and" / "want and" mixed
# messages must stay executable.
INTENT_BRIDGE_TO_TAKING_VERB_PATTERN = (
    r"(?:want|wants|wanted|wanting|like|likes|liked|liking|"
    r"wish|wishes|wished|wishing|need|needs|needed|needing|"
    r"desire|desires|desired|desiring|"
    r"intend|intends|intended|intending|plan|plans|planned|planning|"
    r"try|trying|attempt|attempts|attempting|"
    r"look|looks|looked|looking|seek|seeks|seeking|sought|"
    r"going|mean|meant|meaning|hope|hopes|hoped|hoping|about|supposed|willing|ready|prepared|"
    r"allowed|permitted|require|requires|required|requiring|"
    r"obligate|obligates|obligated|obligating|oblige|obliges|obliged|obliging|"
    r"expect|expects|expected|expecting|"
    r"force|forces|forced|forcing|compel|compels|compelled|compelling|"
    r"mandate|mandates|mandated|mandating|"
    r"pressure|pressures|pressured|pressuring|"
    r"coerce|coerces|coerced|coercing|being)"
)
# Delegated speech/causative verbs that take a person object then "to <action>".
# Shared by the generic delegated path and by nested "ask them to try and" /
# "tell them to go ahead/through with". Progressive having/letting/making are
# the same causative refusals as have/let/make ("I'm not having/letting/making
# them cancel"); allowing/permitting are the same as allow/permit
# ("I'm not allowing/permitting them to cancel"). Asking/telling gerunds
# already work. Do not add getting: "I'm not getting to cancel" is help-seeking.
NEGATION_DELEGATED_VERB_PATTERN = (
    r"(?:ask|asks|asked|asking|tell|tells|told|telling|"
    r"instruct|instructs|instructed|instructing|"
    r"request|requests|requested|requesting|advise|advises|advised|advising|"
    r"direct|directs|directed|directing|order|orders|ordered|ordering|"
    r"authorize|authorizes|authorized|authorizing|urge|urges|urged|urging|get|"
    r"gets|got|have|has|had|having|make|makes|made|making|letting|"
    r"allowing|permitting)"
)
# "There are no circumstances in which I want to cancel" is the same
# prohibition, but "no circumstance(s)" is not immediately after under/in.
# Require in which / under which / where so "There are no circumstances,
# please cancel" stays executable. "There are circumstances in which I want
# to cancel" is affirmative and must not match. Subject tokens stop before
# "not" and before can/could, so "do not forget to cancel" and "I can cancel"
# stay executable, matching the under-no-circumstances controls. Bridge verbs
# stay outside the subject so the shared gap still sees "want to" / "go and".
# Do not add this idiom to NEGATION_PREFIX_PATTERN.
NO_CIRCUMSTANCES_IN_WHICH_IDIOM_PATTERN = (
    r"(?:"
    r"there\s+(?:is|are|was|were)n(?:o)?'?t\s+any\s+"
    r"|there(?:'s|'re)\s+(?:no|not\s+any)\s+"
    r"|(?:there\s+(?:is|are|was|were)\s+)?(?:no|not\s+any)\s+"
    r")"
    r"circumstances?(?!\w)(?:\s+at\s+all(?!\w))?(?:\s*,)?\s+"
    r"(?:(?:in|under)\s+which|where)(?!\w)"
    r"(?:\s*,)?"
)
# Keep this lookahead small. A full bridge-verb alternation here, in front of
# the shared gap, backtracks for seconds on near-misses such as "want to start
# the cancellation".
NO_CIRCUMSTANCES_IN_WHICH_SUBJECT_TOKEN_PATTERN = (
    r"(?!(?:to|but|however|instead|yet|please|not|can|could|"
    r"want|wants|wanted|wanting|need|needs|needed|"
    r"wish|wishes|wished|like|likes|try|trying|attempt|attempting|"
    r"go|going|come|coming|ask|asks|asked|asking|tell|tells|told|"
    r"have|has|had|let|make|makes|made|start|starts)\b)"
    r"[a-z0-9']+(?:[.-][a-z0-9']+)*"
)
NO_CIRCUMSTANCES_IN_WHICH_SUBJECT_PATTERN = (
    r"(?:\s+(?:anyone|someone|everybody|everyone|their|they|this|that|she|"
    r"you|your|our|his|her|the|we|he|it|an|my|i(?:'(?:d|ll|m|ve))?|a)(?!\w)"
    rf"(?:\s+{NO_CIRCUMSTANCES_IN_WHICH_SUBJECT_TOKEN_PATTERN}){{0,3}})?"
)
NO_CIRCUMSTANCES_IN_WHICH_PREFIX_PATTERN = (
    rf"{NO_CIRCUMSTANCES_IN_WHICH_IDIOM_PATTERN}"
    rf"{NEGATION_EMPHASIS_PATTERN}"
    rf"{NO_CIRCUMSTANCES_IN_WHICH_SUBJECT_PATTERN}"
    rf"{UNDER_NO_CIRCUMSTANCES_INVERSION_PATTERN}"
    r"(?:\s+ever\b)?"
    rf"{NEGATION_EMPHASIS_PATTERN}"
)
PROHIBITIVE_IDIOM_PATTERN = (
    rf"(?:{NO_CIRCUMSTANCES_IN_WHICH_IDIOM_PATTERN}|{UNDER_NO_CIRCUMSTANCES_IDIOM_PATTERN})"
)
# "For no reason should you cancel" / "For no reason cancel" are prohibitions.
# Keep this out of PROHIBITIVE_IDIOM_PATTERN so clause-final "cancel for no
# reason", "I will cancel for no reason", and "Cancel for no reason" stay
# affirmative. Parenthetical "I will, for no reason, cancel" and "Please, for
# no reason, cancel" stay affirmative too: a comma after the idiom means the
# phrase is an aside, not the start of the refused action. Negative inversion
# ("should you" / "will I") is a prohibition anywhere. Bare "for no reason
# <action>" is a prohibition at the start of a sentence or after a comma that
# closes an earlier clause ("Please cancel, for no reason reschedule").
# "can"/"could" stay out, same as the other idioms. "either" is not a gap
# token, so "For no reason either cancel or book" is the for-no-reason
# either/or scan, not a wider copy of this prefix. Do not add this idiom to
# NEGATION_PREFIX_PATTERN. Do not fold it into the prohibitive either/or scan.
# "at all" is the same forward intensifier ("for no reason at all should you
# cancel" / "for no reason at all cancel"). Clause-final "cancel for no
# reason at all" and parenthetical "I will, for no reason at all, cancel"
# stay affirmative, same as "for no reason" without the intensifier. The
# intensifier is not inside the idiom token: if it were optional there, the
# comma lookahead would backtrack it off and refuse the parenthetical.
FOR_NO_REASON_IDIOM_PATTERN = r"for\s+no\s+reason(?!\w)"
FOR_NO_REASON_AT_ALL_PATTERN = r"(?:\s+at\s+all(?!\w))?"
FOR_NO_REASON_INVERSION_PATTERN = (
    r"\s+(?:should|would|will|shall|must|do|does|did|am|is|are|was|were)"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_PATTERN}"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_TOKEN_PATTERN}){{0,3}})?"
)
FOR_NO_REASON_PREFIX_PATTERN = (
    rf"(?:"
    rf"(?:^|(?<=[.!?]\s)){FOR_NO_REASON_IDIOM_PATTERN}"
    rf"{FOR_NO_REASON_AT_ALL_PATTERN}(?:\s*,)?"
    rf"(?:{FOR_NO_REASON_INVERSION_PATTERN})?"
    rf"|(?<=,\s){FOR_NO_REASON_IDIOM_PATTERN}(?!\s*,)"
    rf"(?!\s+at\s+all\b\s*,){FOR_NO_REASON_AT_ALL_PATTERN}"
    rf"|{FOR_NO_REASON_IDIOM_PATTERN}{FOR_NO_REASON_AT_ALL_PATTERN}"
    rf"(?:\s*,)?{FOR_NO_REASON_INVERSION_PATTERN}"
    rf")"
    r"(?:\s+ever\b)?"
    rf"{NEGATION_EMPHASIS_PATTERN}"
)
# "Not for the world would I cancel" / "Never for the world should you
# cancel" put the auxiliary and subject between the idiom and the action.
# NEGATION_EMPHASIS already refuses "Don't for the world cancel" and "I would
# not for the world cancel"; it does not cross inversion, same as "Not so much
# as should you cancel". A comma after the idiom stays an aside ("Not for the
# world, would I cancel" / "Not for the world, please cancel"). "can"/"could"
# are not inversion auxiliaries. Not "for all the world". Do not add this
# prefix to NEGATION_PREFIX_PATTERN.
FOR_THE_WORLD_INVERSION_PREFIX_PATTERN = (
    r"(?:not|never)(?!\w)"
    r"(?:\s*,\s*)?\s*for\s+the\s+world(?!\w)"
    r"(?!\s*,)"
    r"\s+(?:should|would|will|shall|must|do|does|did|am|is|are|was|were)(?!\w)"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_PATTERN}"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_TOKEN_PATTERN}){{0,3}})?"
    r"(?:\s+ever\b)?"
)
# "Not for a moment would I cancel" / "Never for a moment should you cancel"
# put the auxiliary and subject between the idiom and the action.
# NEGATION_EMPHASIS already refuses "Don't for a moment cancel" and "I would
# not for a moment cancel"; it does not cross inversion, same as "Not for the
# world would I cancel". A comma after the idiom stays an aside ("Not for a
# moment, would I cancel" / "Not for a moment, please cancel"). "can"/"could"
# are not inversion auxiliaries. Not "for one moment" and not "for a single
# moment". Do not suffix-scan: "Please cancel for a moment" is a brief
# cancel. Do not add this prefix to NEGATION_PREFIX_PATTERN. Do not
# fast-reject on bare "moment".
FOR_A_MOMENT_INVERSION_PREFIX_PATTERN = (
    r"(?:not|never)(?!\w)"
    r"(?:\s*,\s*)?\s*for\s+a\s+moment(?!\w)"
    r"(?!\s*,)"
    r"\s+(?:should|would|will|shall|must|do|does|did|am|is|are|was|were)(?!\w)"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_PATTERN}"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_TOKEN_PATTERN}){{0,3}})?"
    r"(?:\s+ever\b)?"
)
# "Not on your life would I cancel" / "Never on my life should you cancel"
# put the auxiliary and subject between the idiom and the action.
# NEGATION_EMPHASIS already refuses "Don't on your life cancel" and "I would
# not on my life cancel"; it does not cross inversion, same as "Not for the
# world would I cancel". A comma after the idiom stays an aside ("Not on
# your life, would I cancel" / "Not on your life, please cancel").
# "can"/"could" are not inversion auxiliaries. Not "on his/her/their life",
# not "on your sweet life", and not "on your lives". Do not suffix-scan:
# "Please cancel on your life" is an oath to cancel. Do not add this prefix
# to NEGATION_PREFIX_PATTERN. Do not fast-reject on bare "life".
ON_YOUR_LIFE_INVERSION_PREFIX_PATTERN = (
    r"(?:not|never)(?!\w)"
    r"(?:\s*,\s*)?\s*on\s+(?:your|my)\s+life(?!\w)"
    r"(?!\s*,)"
    r"\s+(?:should|would|will|shall|must|do|does|did|am|is|are|was|were)(?!\w)"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_PATTERN}"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_TOKEN_PATTERN}){{0,3}})?"
    r"(?:\s+ever\b)?"
)
# "Not in a million years would I cancel" / "Never in a million years
# should you cancel" put the auxiliary and subject between the idiom and
# the action. NEGATION_EMPHASIS already refuses "Don't in a million years
# cancel" and "I would not in a million years cancel"; it does not cross
# inversion, same as "Not for a moment would I cancel". A comma after the
# idiom stays an aside ("Not in a million years, would I cancel" / "Not in
# a million years, please cancel"). "can"/"could" are not inversion
# auxiliaries. Not "in a thousand/hundred/billion years", not "in one
# million years", and not "for a million years". Do not suffix-scan:
# "Please cancel in a million years" is a far-future cancel. Do not add
# this prefix to NEGATION_PREFIX_PATTERN. Do not fast-reject on bare
# "years" or bare "million".
IN_A_MILLION_YEARS_INVERSION_PREFIX_PATTERN = (
    r"(?:not|never)(?!\w)"
    r"(?:\s*,\s*)?\s*in\s+a\s+million\s+years(?!\w)"
    r"(?!\s*,)"
    r"\s+(?:should|would|will|shall|must|do|does|did|am|is|are|was|were)(?!\w)"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_PATTERN}"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_TOKEN_PATTERN}){{0,3}})?"
    r"(?:\s+ever\b)?"
)
# "Not in this lifetime would I cancel" / "Never in this lifetime should
# you cancel" put the auxiliary and subject between the idiom and the
# action. NEGATION_EMPHASIS already refuses "Don't in this lifetime
# cancel" and "I would not in this lifetime cancel"; it does not cross
# inversion, same as "Not in a million years would I cancel". A comma
# after the idiom stays an aside ("Not in this lifetime, would I cancel"
# / "Not in this lifetime, please cancel"). "can"/"could" are not
# inversion auxiliaries. Not "in my/your/our/his/her/their lifetime",
# not "in a/one/the lifetime", not "for this lifetime", and not "in this
# life". Do not suffix-scan: "Please cancel in this lifetime" is a cancel
# during this life. Do not add this prefix to NEGATION_PREFIX_PATTERN.
# Do not fast-reject on bare "lifetime" or bare "life".
IN_THIS_LIFETIME_INVERSION_PREFIX_PATTERN = (
    r"(?:not|never)(?!\w)"
    r"(?:\s*,\s*)?\s*in\s+this\s+lifetime(?!\w)"
    r"(?!\s*,)"
    r"\s+(?:should|would|will|shall|must|do|does|did|am|is|are|was|were)(?!\w)"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_PATTERN}"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_TOKEN_PATTERN}){{0,3}})?"
    r"(?:\s+ever\b)?"
)
# "Not for a second would I cancel" / "Never for a second should you
# cancel" put the auxiliary and subject between the idiom and the action.
# NEGATION_EMPHASIS already refuses "Don't for a second cancel" and "I
# would not for a second cancel"; it does not cross inversion, same as
# "Not for a moment would I cancel". A comma after the idiom stays an
# aside ("Not for a second, would I cancel" / "Not for a second, please
# cancel"). "can"/"could" are not inversion auxiliaries. Not "for one
# second", not "for a single second", and not "for a minute". Do not
# suffix-scan: "Please cancel for a second" is a brief cancel. Do not add
# this prefix to NEGATION_PREFIX_PATTERN. Do not fast-reject on bare
# "second".
FOR_A_SECOND_INVERSION_PREFIX_PATTERN = (
    r"(?:not|never)(?!\w)"
    r"(?:\s*,\s*)?\s*for\s+a\s+second(?!\w)"
    r"(?!\s*,)"
    r"\s+(?:should|would|will|shall|must|do|does|did|am|is|are|was|were)(?!\w)"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_PATTERN}"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_TOKEN_PATTERN}){{0,3}})?"
    r"(?:\s+ever\b)?"
)
# "Not for love or money would I cancel" / "Never for love or money
# should you cancel" put the auxiliary and subject between the idiom and
# the action. NEGATION_EMPHASIS already refuses "Don't for love or money
# cancel" and "I would not for love or money cancel"; it does not cross
# inversion, same as "Not for a second would I cancel". A comma after the
# idiom stays an aside ("Not for love or money, would I cancel" / "Not for
# love or money, please cancel"). "can"/"could" are not inversion
# auxiliaries. Not "for love" or "for money" alone, not "for love nor/and
# money", and not "for love or for money". Do not suffix-scan: "Please
# cancel for love or money" is an inducement to cancel. Do not add this
# prefix to NEGATION_PREFIX_PATTERN. Do not fast-reject on bare "love" or
# bare "money".
FOR_LOVE_OR_MONEY_INVERSION_PREFIX_PATTERN = (
    r"(?:not|never)(?!\w)"
    r"(?:\s*,\s*)?\s*for\s+love\s+or\s+money(?!\w)"
    r"(?!\s*,)"
    r"\s+(?:should|would|will|shall|must|do|does|did|am|is|are|was|were)(?!\w)"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_PATTERN}"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_TOKEN_PATTERN}){{0,3}})?"
    r"(?:\s+ever\b)?"
)
# "Not for a minute would I cancel" / "Never for a minute should you
# cancel" put the auxiliary and subject between the idiom and the action.
# NEGATION_EMPHASIS already refuses "Don't for a minute cancel" and "I
# would not for a minute cancel"; it does not cross inversion, same as
# "Not for a second would I cancel". A comma after the idiom stays an
# aside ("Not for a minute, would I cancel" / "Not for a minute, please
# cancel"). "can"/"could" are not inversion auxiliaries. Not "for one
# minute", not "for a single minute", not "for just a minute", not "for
# the minute", and not "in a minute". Do not suffix-scan: "Please cancel
# for a minute" is a brief cancel. Do not add this prefix to
# NEGATION_PREFIX_PATTERN. Do not fast-reject on bare "minute".
FOR_A_MINUTE_INVERSION_PREFIX_PATTERN = (
    r"(?:not|never)(?!\w)"
    r"(?:\s*,\s*)?\s*for\s+a\s+minute(?!\w)"
    r"(?!\s*,)"
    r"\s+(?:should|would|will|shall|must|do|does|did|am|is|are|was|were)(?!\w)"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_PATTERN}"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_TOKEN_PATTERN}){{0,3}})?"
    r"(?:\s+ever\b)?"
)
# "Not on my watch would I cancel" / "Never on my watch should you
# cancel" put the auxiliary and subject between the idiom and the action.
# NEGATION_EMPHASIS already refuses "Don't on my watch cancel" and "I
# would not on my watch cancel"; it does not cross inversion, same as
# "Not for a minute would I cancel". A comma after the idiom stays an
# aside ("Not on my watch, would I cancel" / "Not on my watch, please
# cancel"). "can"/"could" are not inversion auxiliaries. Not "on your
# watch", not "on our/his/her/their watch", not "on the watch", and not
# "on my night watch". Do not suffix-scan: "Please cancel on my watch"
# is a cancel during the shift. Do not add this prefix to
# NEGATION_PREFIX_PATTERN. Do not fast-reject on bare "watch".
ON_MY_WATCH_INVERSION_PREFIX_PATTERN = (
    r"(?:not|never)(?!\w)"
    r"(?:\s*,\s*)?\s*on\s+my\s+watch(?!\w)"
    r"(?!\s*,)"
    r"\s+(?:should|would|will|shall|must|do|does|did|am|is|are|was|were)(?!\w)"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_PATTERN}"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_TOKEN_PATTERN}){{0,3}})?"
    r"(?:\s+ever\b)?"
)
# "Not for all the tea in China would I cancel" / "Never for all the tea
# in China should you cancel" put the auxiliary and subject between the
# idiom and the action. NEGATION_EMPHASIS already refuses "Don't for all
# the tea in China cancel" and "I would not for all the tea in China
# cancel"; it does not cross inversion, same as "Not on my watch would I
# cancel". A comma after the idiom stays an aside ("Not for all the tea
# in China, would I cancel" / "Not for all the tea in China, please
# cancel"). "can"/"could" are not inversion auxiliaries. Not "for all the
# tea" without "in China", not "for all of the tea in China", not "for
# all the teas in China", and not "in all the tea in China". Do not
# suffix-scan: "Please cancel for all the tea in China" is an inducement
# to cancel. Do not add this prefix to NEGATION_PREFIX_PATTERN. Do not
# fast-reject on bare "tea" or bare "China".
FOR_ALL_THE_TEA_IN_CHINA_INVERSION_PREFIX_PATTERN = (
    r"(?:not|never)(?!\w)"
    r"(?:\s*,\s*)?\s*for\s+all\s+the\s+tea\s+in\s+china(?!\w)"
    r"(?!\s*,)"
    r"\s+(?:should|would|will|shall|must|do|does|did|am|is|are|was|were)(?!\w)"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_PATTERN}"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_TOKEN_PATTERN}){{0,3}})?"
    r"(?:\s+ever\b)?"
)
# "Not by a long shot would I cancel" / "Never by a long shot should you
# cancel" put the auxiliary and subject between the idiom and the action.
# NEGATION_EMPHASIS already refuses "Don't by a long shot cancel" and "I
# would not by a long shot cancel"; it does not cross inversion, same as
# "Not for all the tea in China would I cancel". A comma after the idiom
# stays an aside ("Not by a long shot, would I cancel" / "Not by a long
# shot, please cancel"). "can"/"could" are not inversion auxiliaries. Not
# "by the long shot", not "by a longer shot", not "by a very long shot",
# not "by long shot", and not "in/for a long shot". Do not suffix-scan:
# "Please cancel by a long shot" is a margin, not a prohibition. Do not
# add this prefix to NEGATION_PREFIX_PATTERN. Do not fast-reject on bare
# "shot" or bare "long".
BY_A_LONG_SHOT_INVERSION_PREFIX_PATTERN = (
    r"(?:not|never)(?!\w)"
    r"(?:\s*,\s*)?\s*by\s+a\s+long\s+shot(?!\w)"
    r"(?!\s*,)"
    r"\s+(?:should|would|will|shall|must|do|does|did|am|is|are|was|were)(?!\w)"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_PATTERN}"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_TOKEN_PATTERN}){{0,3}})?"
    r"(?:\s+ever\b)?"
)
# "Not in your wildest dreams would I cancel" / "Never in my wildest
# dreams should you cancel" put the auxiliary and subject between the
# idiom and the action. NEGATION_EMPHASIS already refuses "Don't in your
# wildest dreams cancel" and "I would not in my wildest dreams cancel";
# it does not cross inversion, same as "Not by a long shot would I
# cancel". A comma after the idiom stays an aside ("Not in your wildest
# dreams, would I cancel" / "Not in your wildest dreams, please cancel").
# "can"/"could" are not inversion auxiliaries. Not "in our/his/her/their
# wildest dreams", not "in the wildest dreams", not "in your wildest
# dream", and not "for/on your wildest dreams". Do not suffix-scan:
# "Please cancel in your wildest dreams" is not a prohibition. Do not
# add this prefix to NEGATION_PREFIX_PATTERN. Do not fast-reject on bare
# "dream", bare "dreams", or bare "wildest".
IN_YOUR_WILDEST_DREAMS_INVERSION_PREFIX_PATTERN = (
    r"(?:not|never)(?!\w)"
    r"(?:\s*,\s*)?\s*in\s+(?:your|my)\s+wildest\s+dreams(?!\w)"
    r"(?!\s*,)"
    r"\s+(?:should|would|will|shall|must|do|does|did|am|is|are|was|were)(?!\w)"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_PATTERN}"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_TOKEN_PATTERN}){{0,3}})?"
    r"(?:\s+ever\b)?"
)
# "Not a chance would I cancel" / "Not a chance will I cancel" put the
# auxiliary and subject between the idiom and the action. "not a chance"
# is itself the refusal, so it is not an emphasis after a separate
# negation and it does not belong in NEGATION_EMPHASIS_PATTERN or
# NEGATION_ADVERB_PATTERN. "I have not a chance to cancel", "I haven't a
# chance to cancel", and "do not miss a chance to cancel" are opportunity,
# not this prohibition. A comma after the idiom stays an aside ("Not a
# chance, please cancel" / "Not a chance, would I cancel"). "can"/"could"
# are not inversion auxiliaries. Subject-first "Not a chance I will
# cancel" and "There is not a chance I will cancel" stay executable.
# "Not a chance will I forget to cancel" follows the other inversion
# scans: "forget" sits in the subject span, so the action is refused.
# There is no "Don't not a chance forget to cancel" emphasis form.
# Not "never a chance", not "no chance", not "not a chance in hell",
# not "not one/any/the chance", not "not a real chance", not "not just
# a chance", and not "fat chance". Not "by any chance": that emphasis
# is separate. An extra word after "chance" ("tonight", "in hell",
# "'s sake") does not attach. Do not suffix-scan: "Cancel, not a chance"
# and "I will cancel, not a chance" stay on the earlier keyword. Do not
# add this prefix to NEGATION_PREFIX_PATTERN. Do not fast-reject on bare
# "chance".
NOT_A_CHANCE_INVERSION_PREFIX_PATTERN = (
    r"not(?!\w)"
    r"\s+a\s+chance(?!\w)"
    r"(?!\s*,)"
    r"\s+(?:should|would|will|shall|must|do|does|did|am|is|are|was|were)(?!\w)"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_PATTERN}"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_TOKEN_PATTERN}){{0,3}})?"
    r"(?:\s+ever\b)?"
)
# "Like hell would I cancel" / "Like hell will I cancel" put the auxiliary
# and subject between the idiom and the action. "like hell" is itself the
# refusal, so it is not an emphasis after a separate negation and it does
# not belong in NEGATION_EMPHASIS_PATTERN or NEGATION_ADVERB_PATTERN.
# Post-verbal "like hell" is a degree intensifier ("I will cancel like
# hell", "it hurts like hell, please cancel"), not this prohibition. A
# comma after the idiom stays an aside ("Like hell, please cancel" / "Like
# hell, would I cancel"). "can"/"could" are not inversion auxiliaries.
# Subject-first "Like hell I will cancel" and "Like hell I'll cancel" stay
# executable. "Like hell will I forget to cancel" follows the other
# inversion scans: "forget" sits in the subject span, so the action is
# refused. There is no "Don't like hell forget to cancel" emphasis form.
# Not "the hell", not "what the hell", not "like the hell", and not "a
# hell of". An extra word after "hell" ("tonight", "'s sake", "really")
# does not attach. Do not suffix-scan: "Cancel, like hell" and "I will
# cancel like hell" stay on the earlier keyword. Do not add this prefix
# to NEGATION_PREFIX_PATTERN. Do not fast-reject on bare "hell" or bare
# "like".
LIKE_HELL_INVERSION_PREFIX_PATTERN = (
    r"like(?!\w)"
    r"\s+hell(?!\w)"
    r"(?!\s*,)"
    r"\s+(?:should|would|will|shall|must|do|does|did|am|is|are|was|were)(?!\w)"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_PATTERN}"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_TOKEN_PATTERN}){{0,3}})?"
    r"(?:\s+ever\b)?"
)
# "No way in hell would I cancel" / "No way in hell will I cancel" put the
# auxiliary and subject between the idiom and the action. "no way in hell"
# is itself the refusal, so it is not an emphasis after a separate negation
# and it does not belong in NEGATION_EMPHASIS_PATTERN or
# NEGATION_ADVERB_PATTERN. Bare "No way will I cancel" without "in hell" is
# NO_WAY_INVERSION_PREFIX_PATTERN. "not a chance in hell" and "like hell"
# are different idioms. A comma after
# the idiom stays an aside ("No way in hell, please cancel" / "No way in
# hell, would I cancel"). "can"/"could" are not inversion auxiliaries.
# Subject-first "No way in hell I will cancel" and "No way in hell I'll
# cancel" stay executable. "No way in hell will I forget to cancel" follows
# the other inversion scans: "forget" sits in the subject span, so the
# action is refused. There is no "Don't no way in hell forget to cancel"
# emphasis form. Not "the hell", not "what the hell". Bare "no way" plus an
# auxiliary is a separate scan. Not
# "no way in the hell", not "no way into hell", and not "a way in hell".
# An extra word after "hell" ("tonight", "'s sake", "really") does not
# attach. Do not suffix-scan: "Cancel, no way in hell" and "I will cancel
# no way in hell" stay on the earlier keyword. Do not add this prefix to
# NEGATION_PREFIX_PATTERN. Do not fast-reject on bare "hell", bare "way",
# or bare "no".
NO_WAY_IN_HELL_INVERSION_PREFIX_PATTERN = (
    r"no(?!\w)"
    r"\s+way(?!\w)"
    r"\s+in(?!\w)"
    r"\s+hell(?!\w)"
    r"(?!\s*,)"
    r"\s+(?:should|would|will|shall|must|do|does|did|am|is|are|was|were)(?!\w)"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_PATTERN}"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_TOKEN_PATTERN}){{0,3}})?"
    r"(?:\s+ever\b)?"
)
# "No way on earth would I cancel" / "No way on earth will I cancel" put the
# auxiliary and subject between the idiom and the action. "no way on earth"
# is itself the refusal, so it is not an emphasis after a separate negation
# and it does not belong in NEGATION_EMPHASIS_PATTERN or
# NEGATION_ADVERB_PATTERN. Bare "No way will I cancel" without "on earth" is
# NO_WAY_INVERSION_PREFIX_PATTERN. "No way in hell" is
# NO_WAY_IN_HELL_INVERSION_PREFIX_PATTERN. "No way in the world" is
# NO_WAY_IN_THE_WORLD_INVERSION_PREFIX_PATTERN. A comma after the idiom stays
# an aside ("No way on earth, please cancel" / "No way on earth, would I
# cancel"). "can"/"could" are not inversion auxiliaries. Subject-first "No way
# on earth I will cancel" and "No way on earth I'll cancel" stay executable.
# "There's no way on earth I will cancel" and "There is no way on earth to
# cancel" stay
# executable because the next word is not an inversion auxiliary. "No way on
# earth will I forget to cancel" follows the other inversion scans: "forget"
# sits in the subject span, so the action is refused. There is no "Don't no
# way on earth forget to cancel" emphasis form. "No way on this earth" stays
# on NO_WAY_ON_THIS_EARTH_INVERSION_PREFIX_PATTERN. "No way on the earth" stays
# on NO_WAY_ON_THE_EARTH_INVERSION_PREFIX_PATTERN ("the" is not absent). "No way
# on God's earth" stays on NO_WAY_ON_GODS_EARTH_INVERSION_PREFIX_PATTERN
# ("God's" is not absent). Not "on earth" without "no way". An extra
# word after "earth" ("tonight", "'s sake", "really") does not attach.
# "earthly" does not attach. Do not suffix-scan: "Cancel, no way on earth"
# and "I will cancel no way on earth" stay on the earlier keyword. Do not add
# this prefix to NEGATION_PREFIX_PATTERN. Do not fast-reject on bare "earth",
# bare "way", or bare "no".
NO_WAY_ON_EARTH_INVERSION_PREFIX_PATTERN = (
    r"no(?!\w)"
    r"\s+way(?!\w)"
    r"\s+on(?!\w)"
    r"\s+earth(?!\w)"
    r"(?!\s*,)"
    r"\s+(?:should|would|will|shall|must|do|does|did|am|is|are|was|were)(?!\w)"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_PATTERN}"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_TOKEN_PATTERN}){{0,3}})?"
    r"(?:\s+ever\b)?"
)
# "No way on this earth would I cancel" / "No way on this earth will I cancel"
# put the auxiliary and subject between the idiom and the action. "no way on
# this earth" is itself the refusal, so it is not an emphasis after a separate
# negation and it does not belong in NEGATION_EMPHASIS_PATTERN or
# NEGATION_ADVERB_PATTERN. Bare "No way will I cancel" without "on this earth"
# is NO_WAY_INVERSION_PREFIX_PATTERN. "No way on earth" is
# NO_WAY_ON_EARTH_INVERSION_PREFIX_PATTERN ("this" is not absent). "No way in
# hell", "no way in the world", and "no way in this world" are different
# idioms. A comma after the idiom stays an aside ("No way on this earth,
# please cancel" / "No way on this earth, would I cancel"). "can"/"could" are
# not inversion auxiliaries. Subject-first "No way on this earth I will
# cancel" and "No way on this earth I'll cancel" stay executable. "There's no
# way on this earth I will cancel" and "There is no way on this earth to
# cancel" stay executable because the next word is not an inversion auxiliary.
# "No way on this earth will I forget to cancel" follows the other inversion
# scans: "forget" sits in the subject span, so the action is refused. There is
# no "Don't no way on this earth forget to cancel" emphasis form. "No way on
# the earth" stays on NO_WAY_ON_THE_EARTH_INVERSION_PREFIX_PATTERN ("the" is
# not "this"). "No way on God's earth" stays on
# NO_WAY_ON_GODS_EARTH_INVERSION_PREFIX_PATTERN ("God's" is not "this"). Not
# "no way onto this earth", and not "on this earth" without "no way". An extra
# word after "earth"
# ("tonight", "'s sake", "really") does not attach. "earthly" and "earths" do
# not attach. Do not suffix-scan: "Cancel, no way on this earth" and "I will
# cancel no way on this earth" stay on the earlier keyword. Do not add this
# prefix to NEGATION_PREFIX_PATTERN. Do not fast-reject on bare "earth", bare
# "this", bare "way", or bare "no". Not "not a chance on this earth".
NO_WAY_ON_THIS_EARTH_INVERSION_PREFIX_PATTERN = (
    r"no(?!\w)"
    r"\s+way(?!\w)"
    r"\s+on(?!\w)"
    r"\s+this(?!\w)"
    r"\s+earth(?!\w)"
    r"(?!\s*,)"
    r"\s+(?:should|would|will|shall|must|do|does|did|am|is|are|was|were)(?!\w)"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_PATTERN}"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_TOKEN_PATTERN}){{0,3}})?"
    r"(?:\s+ever\b)?"
)
# "No way on the earth would I cancel" / "No way on the earth will I cancel"
# put the auxiliary and subject between the idiom and the action. "no way on
# the earth" is itself the refusal, so it is not an emphasis after a separate
# negation and it does not belong in NEGATION_EMPHASIS_PATTERN or
# NEGATION_ADVERB_PATTERN. Bare "No way will I cancel" without "on the earth"
# is NO_WAY_INVERSION_PREFIX_PATTERN. "No way on earth" is
# NO_WAY_ON_EARTH_INVERSION_PREFIX_PATTERN ("the" is not absent). "No way on
# this earth" is NO_WAY_ON_THIS_EARTH_INVERSION_PREFIX_PATTERN ("the" is not
# "this"). "No way in hell", "no way in the world", and "no way in this world"
# are different idioms. A comma after the idiom stays an aside ("No way on
# the earth, please cancel" / "No way on the earth, would I cancel").
# "can"/"could" are not inversion auxiliaries. Subject-first "No way on the
# earth I will cancel" and "No way on the earth I'll cancel" stay executable.
# "There's no way on the earth I will cancel" and "There is no way on the
# earth to cancel" stay executable because the next word is not an inversion
# auxiliary. "No way on the earth will I forget to cancel" follows the other
# inversion scans: "forget" sits in the subject span, so the action is
# refused. There is no "Don't no way on the earth forget to cancel" emphasis
# form. "No way on God's earth" stays on
# NO_WAY_ON_GODS_EARTH_INVERSION_PREFIX_PATTERN ("God's" is not "the"). Not
# "no way onto the earth", and not "on the earth" without "no way". An extra
# word after "earth" ("tonight",
# "'s sake", "really") does not attach. "earthly" and "earths" do not attach.
# Do not suffix-scan: "Cancel, no way on the earth" and "I will cancel no way
# on the earth" stay on the earlier keyword. Do not add this prefix to
# NEGATION_PREFIX_PATTERN. Do not fast-reject on bare "earth", bare "the",
# bare "way", or bare "no". Not "not a chance on the earth".
NO_WAY_ON_THE_EARTH_INVERSION_PREFIX_PATTERN = (
    r"no(?!\w)"
    r"\s+way(?!\w)"
    r"\s+on(?!\w)"
    r"\s+the(?!\w)"
    r"\s+earth(?!\w)"
    r"(?!\s*,)"
    r"\s+(?:should|would|will|shall|must|do|does|did|am|is|are|was|were)(?!\w)"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_PATTERN}"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_TOKEN_PATTERN}){{0,3}})?"
    r"(?:\s+ever\b)?"
)
# "No way on God's earth would I cancel" / "No way on God's earth will I cancel"
# put the auxiliary and subject between the idiom and the action. "no way on
# God's earth" is itself the refusal, so it is not an emphasis after a separate
# negation and it does not belong in NEGATION_EMPHASIS_PATTERN or
# NEGATION_ADVERB_PATTERN. Bare "No way will I cancel" without "on God's earth"
# is NO_WAY_INVERSION_PREFIX_PATTERN. "No way on earth" is
# NO_WAY_ON_EARTH_INVERSION_PREFIX_PATTERN ("God's" is not absent). "No way on
# the earth" is NO_WAY_ON_THE_EARTH_INVERSION_PREFIX_PATTERN ("God's" is not
# "the"). "No way on this earth" is
# NO_WAY_ON_THIS_EARTH_INVERSION_PREFIX_PATTERN ("God's" is not "this"). "No way
# in hell", "no way in the world", and "no way in this world" are different
# idioms. A comma after the idiom stays an aside ("No way on God's earth,
# please cancel" / "No way on God's earth, would I cancel"). "can"/"could" are
# not inversion auxiliaries. Subject-first "No way on God's earth I will
# cancel" and "No way on God's earth I'll cancel" stay executable. "There's no
# way on God's earth I will cancel" and "There is no way on God's earth to
# cancel" stay executable because the next word is not an inversion auxiliary.
# "No way on God's earth will I forget to cancel" follows the other inversion
# scans: "forget" sits in the subject span, so the action is refused. There is
# no "Don't no way on God's earth forget to cancel" emphasis form. "No way on
# God's green earth" stays on NO_WAY_ON_GODS_GREEN_EARTH_INVERSION_PREFIX_PATTERN
# ("green" is not absent). Not "no way onto God's earth", not "no way on Gods
# earth", and not "on God's earth" without "no way". An extra word after
# "earth" ("tonight", "'s sake", "really") does not attach. "earthly" and
# "earths" do not attach. "gods'" does not attach. Do not suffix-scan:
# "Cancel, no way on God's earth" and "I will cancel no way on God's earth"
# stay on the earlier keyword. Do not add this prefix to
# NEGATION_PREFIX_PATTERN. Do not fast-reject on bare "earth", bare "god",
# bare "way", or bare "no". Not "not a chance on God's earth".
NO_WAY_ON_GODS_EARTH_INVERSION_PREFIX_PATTERN = (
    r"no(?!\w)"
    r"\s+way(?!\w)"
    r"\s+on(?!\w)"
    r"\s+god's(?!\w)"
    r"\s+earth(?!\w)"
    r"(?!\s*,)"
    r"\s+(?:should|would|will|shall|must|do|does|did|am|is|are|was|were)(?!\w)"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_PATTERN}"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_TOKEN_PATTERN}){{0,3}})?"
    r"(?:\s+ever\b)?"
)
# "No way on God's green earth would I cancel" / "No way on God's green earth
# will I cancel" put the auxiliary and subject between the idiom and the
# action. "no way on God's green earth" is itself the refusal, so it is not an
# emphasis after a separate negation and it does not belong in
# NEGATION_EMPHASIS_PATTERN or NEGATION_ADVERB_PATTERN. Bare "No way will I
# cancel" without "on God's green earth" is NO_WAY_INVERSION_PREFIX_PATTERN.
# "No way on God's earth" is NO_WAY_ON_GODS_EARTH_INVERSION_PREFIX_PATTERN
# ("green" is not absent). "No way on earth" is
# NO_WAY_ON_EARTH_INVERSION_PREFIX_PATTERN ("God's green" is not absent). "No
# way on the earth" is NO_WAY_ON_THE_EARTH_INVERSION_PREFIX_PATTERN. "No way on
# this earth" is NO_WAY_ON_THIS_EARTH_INVERSION_PREFIX_PATTERN. "No way in
# hell", "no way in the world", and "no way in this world" are different
# idioms. A comma after the idiom stays an aside ("No way on God's green earth,
# please cancel" / "No way on God's green earth, would I cancel"). "can"/"could"
# are not inversion auxiliaries. Subject-first "No way on God's green earth I
# will cancel" and "No way on God's green earth I'll cancel" stay executable.
# "There's no way on God's green earth I will cancel" and "There is no way on
# God's green earth to cancel" stay executable because the next word is not an
# inversion auxiliary. "No way on God's green earth will I forget to cancel"
# follows the other inversion scans: "forget" sits in the subject span, so the
# action is refused. There is no "Don't no way on God's green earth forget to
# cancel" emphasis form. "No way on God's good green earth" stays on
# NO_WAY_ON_GODS_GOOD_GREEN_EARTH_INVERSION_PREFIX_PATTERN ("good" is not
# absent). Not "no way onto God's green earth", not "no way on Gods green
# earth", and not "on God's green earth" without "no way". An extra word after
# "earth" ("tonight", "'s sake", "really") does not attach. "earthly" and
# "earths" do not attach. "greener" does not attach. "gods'" does not attach.
# Do not suffix-scan: "Cancel, no way on God's green earth" and "I will cancel
# no way on God's green earth" stay on the earlier keyword. Do not add this
# prefix to NEGATION_PREFIX_PATTERN. Do not fast-reject on bare "earth", bare
# "green", bare "god", bare "way", or bare "no". Not "not a chance on God's
# green earth".
NO_WAY_ON_GODS_GREEN_EARTH_INVERSION_PREFIX_PATTERN = (
    r"no(?!\w)"
    r"\s+way(?!\w)"
    r"\s+on(?!\w)"
    r"\s+god's(?!\w)"
    r"\s+green(?!\w)"
    r"\s+earth(?!\w)"
    r"(?!\s*,)"
    r"\s+(?:should|would|will|shall|must|do|does|did|am|is|are|was|were)(?!\w)"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_PATTERN}"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_TOKEN_PATTERN}){{0,3}})?"
    r"(?:\s+ever\b)?"
)
# "No way on God's good green earth would I cancel" / "No way on God's good
# green earth will I cancel" put the auxiliary and subject between the idiom
# and the action. "no way on God's good green earth" is itself the refusal, so
# it is not an emphasis after a separate negation and it does not belong in
# NEGATION_EMPHASIS_PATTERN or NEGATION_ADVERB_PATTERN. Bare "No way will I
# cancel" without "on God's good green earth" is NO_WAY_INVERSION_PREFIX_PATTERN.
# "No way on God's green earth" is
# NO_WAY_ON_GODS_GREEN_EARTH_INVERSION_PREFIX_PATTERN ("good" is not absent).
# "No way on God's earth" is NO_WAY_ON_GODS_EARTH_INVERSION_PREFIX_PATTERN
# ("good green" is not absent). "No way on earth" is
# NO_WAY_ON_EARTH_INVERSION_PREFIX_PATTERN. "No way on the earth" is
# NO_WAY_ON_THE_EARTH_INVERSION_PREFIX_PATTERN. "No way on this earth" is
# NO_WAY_ON_THIS_EARTH_INVERSION_PREFIX_PATTERN. "No way in hell", "no way in
# the world", and "no way in this world" are different idioms. A comma after
# the idiom stays an aside ("No way on God's good green earth, please cancel" /
# "No way on God's good green earth, would I cancel"). "can"/"could" are not
# inversion auxiliaries. Subject-first "No way on God's good green earth I will
# cancel" and "No way on God's good green earth I'll cancel" stay executable.
# "There's no way on God's good green earth I will cancel" and "There is no way
# on God's good green earth to cancel" stay executable because the next word is
# not an inversion auxiliary. "No way on God's good green earth will I forget
# to cancel" follows the other inversion scans: "forget" sits in the subject
# span, so the action is refused. There is no "Don't no way on God's good green
# earth forget to cancel" emphasis form. Not "no way on God's very good green
# earth" ("very" is not absent), not "no way onto God's good green earth", not
# "no way on Gods good green earth", and not "on God's good green earth" without
# "no way". An extra word after "earth" ("tonight", "'s sake", "really") does
# not attach. "earthly" and "earths" do not attach. "greener" does not attach.
# "goods" and "goodly" do not attach. "gods'" does not attach. Do not
# suffix-scan: "Cancel, no way on God's good green earth" and "I will cancel no
# way on God's good green earth" stay on the earlier keyword. Do not add this
# prefix to NEGATION_PREFIX_PATTERN. Do not fast-reject on bare "earth", bare
# "green", bare "good", bare "god", bare "way", or bare "no". Not "not a chance
# on God's good green earth".
NO_WAY_ON_GODS_GOOD_GREEN_EARTH_INVERSION_PREFIX_PATTERN = (
    r"no(?!\w)"
    r"\s+way(?!\w)"
    r"\s+on(?!\w)"
    r"\s+god's(?!\w)"
    r"\s+good(?!\w)"
    r"\s+green(?!\w)"
    r"\s+earth(?!\w)"
    r"(?!\s*,)"
    r"\s+(?:should|would|will|shall|must|do|does|did|am|is|are|was|were)(?!\w)"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_PATTERN}"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_TOKEN_PATTERN}){{0,3}})?"
    r"(?:\s+ever\b)?"
)
# "No way in the world would I cancel" / "No way in the world will I cancel"
# put the auxiliary and subject between the idiom and the action. "no way in
# the world" is itself the refusal, so it is not an emphasis after a separate
# negation and it does not belong in NEGATION_EMPHASIS_PATTERN or
# NEGATION_ADVERB_PATTERN. Bare "No way will I cancel" without "in the world"
# is NO_WAY_INVERSION_PREFIX_PATTERN. "No way in hell" and "no way on earth"
# are different idioms. A comma after the idiom stays an aside ("No way in
# the world, please cancel" / "No way in the world, would I cancel").
# "can"/"could" are not inversion auxiliaries. Subject-first "No way in the
# world I will cancel" and "No way in the world I'll cancel" stay executable.
# "There's no way in the world I will cancel" and "There is no way in the
# world to cancel" stay executable because the next word is not an inversion
# auxiliary. "No way in the world will I forget to cancel" follows the other
# inversion scans: "forget" sits in the subject span, so the action is
# refused. There is no "Don't no way in the world forget to cancel" emphasis
# form. "No way in this world" stays on
# NO_WAY_IN_THIS_WORLD_INVERSION_PREFIX_PATTERN. Not "no way in a world",
# not "no way in the whole world", not "no way into the world", and not
# "in the world" without "no way". An extra word after "world" ("tonight",
# "'s sake", "really") does not attach. "worlds" and "worldly" do not
# attach. Do not suffix-scan: "Cancel, no way in the world" and "I will
# cancel no way in the world" stay on the earlier keyword. Do not add this
# prefix to NEGATION_PREFIX_PATTERN. Do not fast-reject on bare "world",
# bare "way", or bare "no". Not "not a chance in the world".
NO_WAY_IN_THE_WORLD_INVERSION_PREFIX_PATTERN = (
    r"no(?!\w)"
    r"\s+way(?!\w)"
    r"\s+in(?!\w)"
    r"\s+the(?!\w)"
    r"\s+world(?!\w)"
    r"(?!\s*,)"
    r"\s+(?:should|would|will|shall|must|do|does|did|am|is|are|was|were)(?!\w)"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_PATTERN}"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_TOKEN_PATTERN}){{0,3}})?"
    r"(?:\s+ever\b)?"
)
# "No way in this world would I cancel" / "No way in this world will I cancel"
# put the auxiliary and subject between the idiom and the action. "no way in
# this world" is itself the refusal, so it is not an emphasis after a separate
# negation and it does not belong in NEGATION_EMPHASIS_PATTERN or
# NEGATION_ADVERB_PATTERN. Bare "No way will I cancel" without "in this world"
# is NO_WAY_INVERSION_PREFIX_PATTERN. "No way in the world" is
# NO_WAY_IN_THE_WORLD_INVERSION_PREFIX_PATTERN ("the" is not "this"). "No way
# in hell" and "no way on earth" are different idioms. A comma after the idiom
# stays an aside ("No way in this world, please cancel" / "No way in this
# world, would I cancel"). "can"/"could" are not inversion auxiliaries.
# Subject-first "No way in this world I will cancel" and "No way in this world
# I'll cancel" stay executable. "There's no way in this world I will cancel"
# and "There is no way in this world to cancel" stay executable because the
# next word is not an inversion auxiliary. "No way in this world will I forget
# to cancel" follows the other inversion scans: "forget" sits in the subject
# span, so the action is refused. There is no "Don't no way in this world
# forget to cancel" emphasis form. Not "no way in a world", not "no way in the
# whole world", not "no way into this world", and not "in this world" without
# "no way". An extra word after "world" ("tonight", "'s sake", "really") does
# not attach. "worlds" and "worldly" do not attach. Do not suffix-scan:
# "Cancel, no way in this world" and "I will cancel no way in this world" stay
# on the earlier keyword. Do not add this prefix to NEGATION_PREFIX_PATTERN.
# Do not fast-reject on bare "world", bare "this", bare "way", or bare "no".
# Not "not a chance in this world". "No way on this earth" stays on
# NO_WAY_ON_THIS_EARTH_INVERSION_PREFIX_PATTERN.
NO_WAY_IN_THIS_WORLD_INVERSION_PREFIX_PATTERN = (
    r"no(?!\w)"
    r"\s+way(?!\w)"
    r"\s+in(?!\w)"
    r"\s+this(?!\w)"
    r"\s+world(?!\w)"
    r"(?!\s*,)"
    r"\s+(?:should|would|will|shall|must|do|does|did|am|is|are|was|were)(?!\w)"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_PATTERN}"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_TOKEN_PATTERN}){{0,3}})?"
    r"(?:\s+ever\b)?"
)
# "No way would I cancel" / "No way will I cancel" put the auxiliary and
# subject between the idiom and the action. "no way" is itself the refusal,
# so it is not an emphasis after a separate negation and it does not belong
# in NEGATION_EMPHASIS_PATTERN or NEGATION_ADVERB_PATTERN. "In no way" stays
# on the prohibitive-idiom scan. "No way in hell" stays on
# NO_WAY_IN_HELL_INVERSION_PREFIX_PATTERN: "in" after "way" is not an
# auxiliary, so this pattern does not take that phrase. "No way in the
# world" stays on NO_WAY_IN_THE_WORLD_INVERSION_PREFIX_PATTERN. "No way in
# this world" stays on NO_WAY_IN_THIS_WORLD_INVERSION_PREFIX_PATTERN. A comma
# after the idiom stays an aside ("No way, please cancel" / "No way, would I
# cancel").
# "can"/"could" are not inversion auxiliaries. Subject-first "No way I will
# cancel" and "No way I'll cancel" stay executable. "There's no way I will
# cancel", "There's no way I can cancel", and "There is no way to cancel"
# stay executable because the next word is not an inversion auxiliary.
# "No way will I forget to cancel" follows the other inversion scans:
# "forget" sits in the subject span, so the action is refused. There is no
# "Don't no way forget to cancel" emphasis form. Not "no way in the world"
# (that intensifier is NO_WAY_IN_THE_WORLD_INVERSION_PREFIX_PATTERN; "in the
# world" after "way" is not an auxiliary), not "no way in this world" (that
# intensifier is NO_WAY_IN_THIS_WORLD_INVERSION_PREFIX_PATTERN; "in this world"
# after "way" is not an auxiliary), not "no way on earth" (that intensifier is
# NO_WAY_ON_EARTH_INVERSION_PREFIX_PATTERN; "on" after "way" is not an
# auxiliary), not "no way on this earth" (that intensifier is
# NO_WAY_ON_THIS_EARTH_INVERSION_PREFIX_PATTERN; "on this earth" after "way"
# is not an auxiliary), not "no way on the earth" (that intensifier is
# NO_WAY_ON_THE_EARTH_INVERSION_PREFIX_PATTERN; "on the earth" after "way"
# is not an auxiliary), not "no way on God's earth" (that intensifier is
# NO_WAY_ON_GODS_EARTH_INVERSION_PREFIX_PATTERN; "on God's earth" after "way"
# is not an auxiliary), not "no way on God's green earth" (that intensifier is
# NO_WAY_ON_GODS_GREEN_EARTH_INVERSION_PREFIX_PATTERN; "on God's green earth"
# after "way" is not an auxiliary), not "no way on God's good green earth"
# (that intensifier is
# NO_WAY_ON_GODS_GOOD_GREEN_EARTH_INVERSION_PREFIX_PATTERN; "on God's good green
# earth" after "way" is not an auxiliary), not "no way, shape, or form", and
# not "not a chance in hell". An extra word after "way" ("tonight", "'s sake",
# "really", "on God's very good green earth", "in a world") does not attach.
# "ways" and "wayward" do not attach. Do not suffix-scan: "Cancel, no way" and
# "I will cancel no way" stay on the earlier keyword. Do not add this prefix to
# NEGATION_PREFIX_PATTERN. Do not fast-reject on bare "way" or bare "no".
NO_WAY_INVERSION_PREFIX_PATTERN = (
    r"no(?!\w)"
    r"\s+way(?!\w)"
    r"(?!\s*,)"
    r"\s+(?:should|would|will|shall|must|do|does|did|am|is|are|was|were)(?!\w)"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_PATTERN}"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_TOKEN_PATTERN}){{0,3}})?"
    r"(?:\s+ever\b)?"
)
# "Never will I cancel" / "I never will cancel" / "Nor will I cancel" /
# "Neither would I reschedule" put the auxiliary between the negative and the
# action. Bare "never cancel" and "I will never cancel" are already
# NEGATION_PREFIX_PATTERN. The auxiliary is not a gap token, so "Never will I
# cancel" and "I never will cancel" stayed executable and /execute performed
# the appointment action. "again" / "ever" may sit in front of the auxiliary
# ("Never again will I cancel"). A comma before the auxiliary is an aside
# ("Never, please cancel", "Never, will I cancel", "Nor, please cancel").
# "can"/"could" are not inversion auxiliaries. Copula "is"/"was"/"were"
# plus "too late" stays executable ("Never is it too late to cancel",
# "It's never too late to cancel"). "Never mind", "nevermind", and
# "nevertheless" do
# not attach. "It's never out of the question to cancel" and "Never refuse
# the cancellation" stay on their own scans. "I will neither cancel nor
# reschedule" is not this inversion (the next word is the action). Not a
# suffix scan. Do not add this prefix to NEGATION_PREFIX_PATTERN. Do not
# fast-reject on bare "never", bare "nor", or bare "neither".
NEGATIVE_AUXILIARY_INVERSION_PREFIX_PATTERN = (
    r"(?:never|nor|neither)(?!\w)"
    r"(?:\s+(?:again|ever)\b){0,2}"
    r"(?!\s*,)"
    r"\s+(?:should|would|will|shall|must|do|does|did|(?:am|is|are|was|were)(?!\s+(?:\w+\s+){0,4}too\s+late\b))(?!\w)"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_PATTERN}"
    rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_TOKEN_PATTERN}){{0,3}})?"
    r"(?:\s+ever\b)?"
)
# "I will neither cancel nor reschedule" / "I will neither cancel nor book"
# coordinates the actions themselves. The auxiliary-inversion scan does not
# own this: the next word is the action, not an auxiliary. "not cancel nor
# reschedule" is already NEGATION_PREFIX_PATTERN plus a conjunction, but
# "neither" is not a negation prefix, so both keywords stayed live and
# /execute preferred the refused reschedule, or cancelled when the other
# conjunct was "book". A comma immediately after "neither" is an aside
# ("Neither, please cancel", "Me neither, please cancel"). Subject
# correlatives are not this scan ("Neither John nor I will cancel",
# "Neither of us will cancel"): the next word is not an action. There is
# no suffix scan ("I will cancel neither"). Do not add "neither" to
# NEGATION_PREFIX_PATTERN. Do not fast-reject on bare "neither", bare
# "nor", or bare "or". Not "either ... or" ("Either cancel or reschedule"
# stays a choice). "I'm not going to either cancel or reschedule" is the
# not-either-or scan, not this one.
NEITHER_NOR_BRIDGE_PATTERN = (
    r"(?:going\s+to|gonna|wanna|"
    r"(?:want|wants|wanted|wanting|need|needs|needed|needing)\s+to|"
    r"to)"
)
NEITHER_NOR_NOUN_VERB_PATTERN = r"(?:want|wants|wanted|need|needs|needed)"
NEITHER_NOR_OBJECT_TOKEN_PATTERN = (
    r"(?!(?:to|but|however|instead|yet|please|or|nor|and)\b)"
    r"[a-z0-9']+(?:[.-][a-z0-9']+)*"
)
# "I'm not going to either cancel or reschedule" / "Don't either cancel or
# book" puts "either" between a real negation and the action. "either" is
# not a gap token, so the shared prefix never reaches the keyword and
# /execute performed the refused action ("I'm not going to either cancel
# or book" cancelled; "I'm not going to either cancel or book a new
# appointment" booked). Bare "Either cancel or reschedule" is a choice.
# A comma immediately after "either" is an aside ("Not either, please
# cancel"). A comma between the negation and "either" is an aside
# ("Don't, either cancel or reschedule"). "can't" / "cannot" are ability,
# not this scan. The neither/nor scan does not own this. Not a suffix
# scan ("I will cancel either way"). "I refuse to either cancel or book"
# is the speech-act either/or scan, not this one. Do not add "either" to
# NEGATION_PREFIX_PATTERN. Do not fast-reject on bare "either" or bare "or".
# "I'm not allowed to either cancel or book" / "I'm not permitted to either
# cancel or reschedule" use the same to-bridge as "supposed" / "willing".
# "I'm not required to either cancel or book" / "I'm not obliged to either
# cancel or reschedule" / "I'm not obligated to either cancel or book" /
# "I'm not forced to either cancel or book" / "I'm not expected to either
# cancel or book" are the same participle. It is not a gap token, so
# "either" never reached the keyword and /execute cancelled, rescheduled,
# or booked the appointment the patient had ruled out. "go and either",
# "try to either", "being required", "requiring them to either", "gonna be
# required", and "don't be required" are not this bridge. Do not fold them
# in. "I'm not compelled to either cancel or book" / "I'm not mandated to
# either cancel or reschedule" / "I'm not pressured to either cancel or
# book" / "I'm not coerced to either cancel or book" are the same participle.
# "go and either", "try to either", "being compelled", "compelling them to
# either", "gonna be compelled", "don't be compelled", and "don't compel
# you" are not this bridge. Do not fold them in. "I'm not ordered to
# either cancel or book" / "I'm not ordered to either cancel or
# reschedule" is the same participle. "either" is not a gap token, so the
# delegated "ordered to" path never reached the keyword and /execute
# cancelled, rescheduled, or booked. "go and either", "try to either",
# "being ordered", "ordering them to either", "gonna be ordered", "don't
# be ordered", and "don't order you" are not this bridge. Do not fold
# them in. "I'm not told to either cancel or book" / "I'm not asked to
# either cancel or reschedule" / "I'm not instructed to either cancel
# or book" / "I'm not directed to either cancel or book" are the same
# participle. "either" is not a gap token, so the delegated path never
# reached the keyword and /execute cancelled, rescheduled, or booked.
# "go and either", "try to either", "being told", "telling them to
# either", "gonna be told", "don't be told", and "don't tell you" are
# not this bridge. Do not fold them in. Do not fold "requested",
# "advised", "authorized", "urged", "told into", or "under orders".
# Do not add these participles to NEGATION_PREFIX_PATTERN.
NOT_EITHER_OR_BEFORE_BRIDGE_PATTERN = (
    r"(?:going\s+to|gonna|wanna|about\s+to|"
    r"(?:want|wants|wanted|wanting|need|needs|needed|needing|"
    r"plan|plans|planned|planning|intend|intends|intended|intending|"
    r"try|trying|hope|hopes|hoped|hoping|mean|meant|meaning|"
    r"wish|wishes|wished|like|likes|"
    r"supposed|willing|ready|prepared|allowed|permitted|"
    r"required|obliged|obligated|forced|expected|"
    r"compelled|mandated|pressured|coerced|ordered|"
    r"told|asked|instructed|directed)\s+to|"
    r"want|wants|wanted|need|needs|needed|plan|plans|intend|intends|"
    r"hope|hopes|wish|wishes|like|likes|"
    r"to)"
)
_NOT_EITHER_OR_SPAN_RE: re.Pattern[str] | None = None
# "I refuse to either cancel or book" / "I forbid you to either cancel or
# reschedule" / "God forbid you either cancel or book" put "either" between
# a speech-act verb and the action. The speech-act prefix ends at "to" /
# "from" (or at the god-forbid head), and "either" is not a gap token, so
# the existing speech-act conjunction never reaches the keyword. /execute
# performed the refused action ("I refuse to either cancel or book"
# cancelled; "I refuse to either cancel or book a new appointment" booked).
# The not-either-or scan does not own this: "refuse" / "decline" / "forbid"
# are not negation prefixes. "Don't refuse to either cancel or reschedule"
# negates the speech act and stays a choice. A comma after "either", or
# between the verb and "either", is an aside ("I refuse, either cancel or
# reschedule", "I refuse to either, please cancel"). "I refuse you to
# either cancel or book" is not a refusal. Not a suffix scan ("I refuse to
# cancel either way"). "go and" / "come and" / "go ahead" / "go through
# with" / "try and" are not this bridge: they are the speech-act serial
# either/or scan. Do not fold that scan into this head. Do not add these
# verbs to NEGATION_PREFIX_PATTERN. Do not fast-reject on bare "either",
# bare "or", or bare "nor".
SPEECH_ACT_EITHER_OBJECT_TOKEN_PATTERN = (
    r"(?!(?:to|from|but|however|instead|yet|please|not|either|or|nor|and)\b)"
    r"(?:(?:mr|mrs|ms|dr)\.|[a-z0-9']+(?:[.-][a-z0-9']+)*)"
)
_SPEECH_ACT_EITHER_OR_REFUSE_RE: re.Pattern[str] | None = None
_SPEECH_ACT_EITHER_OR_FORBID_RE: re.Pattern[str] | None = None
# "I refuse to go and either cancel or book" / "I forbid you to go ahead and
# either cancel or reschedule" / "I decline to try and either cancel or
# book" / "God forbid you go and either cancel or book" put a proceed-serial
# between the speech-act complement and "either". The speech-act gap already
# accepts "go and" / "come and" / "go ahead" / "go through with" / "try and",
# but "either" is not a gap token, so that conjunction never reaches the
# keyword. /execute performed the refused action ("I refuse to go and either
# cancel or book" cancelled; "I refuse to go and either cancel or reschedule"
# rescheduled; "I refuse to go and either cancel or book a new appointment"
# booked). The speech-act either/or scan does not own this: those serials are
# not its bridge. "I refuse to try to either cancel or book" is not this
# serial ("try to" is not "try and") and still executes. A comma after
# "either", or "please" before the serial, is an aside ("I refuse to go and
# either, please cancel", "I refuse to, please go and either cancel or
# reschedule"). A comma between the serial and "either" stays affirmative
# ("I refuse to go ahead, either cancel or book", "I refuse to go, and either
# cancel"). "I refuse to go and either cancel" without "or"/"nor" still
# executes. "Don't refuse to go and either" negates the speech act and stays
# executable. "I refuse you to go and either" is not a refusal. "I forbid you
# go and either" has no "to"/"from" and stays executable. Nested "ask them to
# go and either" and "go and try to either" are not this scan. "For no reason
# go and either", "Under no circumstances go and either", and "Don't you dare
# go and either" are not this head. Not a suffix scan. Do not add these
# serials to the speech-act either/or bridge. Do not add "either" to the
# speech-act gap. Do not fold this into the for-no-reason, prohibitive, or
# dare serial heads. Do not fast-reject on bare "either", bare "or", bare
# "nor", bare "go", bare "come", bare "try", or bare "and".
_SPEECH_ACT_SERIAL_EITHER_OR_REFUSE_RE: re.Pattern[str] | None = None
_SPEECH_ACT_SERIAL_EITHER_OR_FORBID_RE: re.Pattern[str] | None = None
_SPEECH_ACT_SERIAL_EITHER_OR_GOD_FORBID_RE: re.Pattern[str] | None = None
# "Under no circumstances either cancel or book" / "In no way either cancel
# or reschedule" / "On no account either cancel or book" put "either"
# between a prohibitive idiom and the action. "either" is not a gap token,
# so the prohibitive conjunction never reaches the keyword and /execute
# performed the refused action ("Under no circumstances either cancel or
# book" cancelled; "Under no circumstances either cancel or reschedule"
# rescheduled). The speech-act either/or scan does not own this: there is
# no refuse/decline/forbid. The not-either-or scan does not own this: there
# is no negation prefix. Inversion that already eats "either" as a subject
# token ("Under no circumstances will I either cancel") stays on the
# existing prefix. A comma after "either" is an aside ("Under no
# circumstances either, please cancel"). A comma after the idiom is still
# the idiom ("Under no circumstances, either cancel or reschedule"), but
# "please" is an aside ("Under no circumstances, please either cancel or
# reschedule"). Subject-first ("Under no circumstances I will either
# cancel or book") and "can"/"could" stay executable. "For no reason" is
# not this idiom: "For no reason either cancel or book" is the for-no-reason
# either/or scan. Not a suffix scan. Do not add "either" to the prohibitive
# gap. Do not fold "for no reason" onto this scan. Do not fast-reject on
# bare "either", bare "or", or bare "nor".
_PROHIBITIVE_EITHER_OR_IDIOM_RE: re.Pattern[str] | None = None
_PROHIBITIVE_EITHER_OR_TAIL_RE: re.Pattern[str] | None = None
# "Under no circumstances go and either cancel or book" / "Under no
# circumstances go ahead and either cancel or reschedule" / "On no account
# try and either cancel or book" put a proceed-serial between the idiom and
# "either". The prohibitive gap already accepts "go and" / "come and" /
# "go ahead" / "go through with" / "try and", but "either" is not a gap
# token, so that conjunction never reaches the keyword. /execute performed
# the refused action ("Under no circumstances go ahead and either cancel or
# book" cancelled; "Under no circumstances go and either cancel or
# reschedule" rescheduled; "Under no circumstances go ahead and either
# cancel or book a new appointment" booked). The prohibitive either/or scan
# does not own this: those serials are not its bridge. "Under no
# circumstances try to either cancel or book" stays on that scan ("try to"
# is the bridge; "try and" is not). A comma after "either", or "please"
# before the serial, is an aside ("Under no circumstances go and either,
# please cancel", "Under no circumstances, please go ahead and either
# cancel or reschedule"). A comma between the serial and "either" stays
# affirmative ("Under no circumstances go ahead, either cancel or book",
# "Under no circumstances go, and either cancel"). "Under no circumstances
# go and either cancel" without "or"/"nor" still executes. Subject-first
# ("Under no circumstances I will go and either cancel or book") and
# "can"/"could" stay executable. Nested "ask them to go and either" and
# "going to go and either" are not this scan. "For no reason go and either"
# is the for-no-reason serial either/or scan, not this idiom. Not a suffix
# scan. Do not add these serials to the prohibitive either/or bridge. Do not
# add "either" to the prohibitive gap. Do not fold this into the dare-serial
# head or the for-no-reason serial head. Do not fast-reject on bare
# "either", bare "or", bare "nor", bare "go", bare "come", bare "try", or
# bare "and".
_PROHIBITIVE_SERIAL_EITHER_OR_IDIOM_RE: re.Pattern[str] | None = None
_PROHIBITIVE_SERIAL_EITHER_OR_TAIL_RE: re.Pattern[str] | None = None
# "For no reason either cancel or book" / "For no reason at all either
# cancel or reschedule" / "Hello, for no reason either cancel or book" put
# "either" between the idiom and the action. "either" is not a gap token, so
# the for-no-reason conjunction never reaches the keyword and /execute
# performed the refused action ("For no reason either cancel or book"
# cancelled; "For no reason either cancel or reschedule" rescheduled; "For
# no reason either cancel or book a new appointment" booked). The prohibitive
# either/or scan does not own this. Clause-final "cancel for no reason" and
# parenthetical "I will, for no reason, either cancel or book" stay
# affirmative. A comma after "either" is an aside ("For no reason either,
# please cancel"). "please" is an aside ("For no reason, please either
# cancel or reschedule"). Subject-first ("For no reason I will either
# cancel or book") and "can"/"could" stay executable. "And for no reason
# either cancel or book" stays executable: the base without "either" is not
# a sentence-initial prohibition. Inversion that already eats "either" as a
# subject token ("For no reason will I either cancel") stays on the existing
# prefix. "go and" / "come and" / "go ahead" / "go through with" / "try and"
# are not this bridge: they are the for-no-reason serial either/or scan.
# Not a suffix scan. Do not add "either" to the for-no-reason gap. Do not
# fold this into the prohibitive either/or scan. Do not fold the serial scan
# into this head. Do not fast-reject on bare "either", bare "or", bare
# "nor", or bare "reason".
FOR_NO_REASON_EITHER_OR_IDIOM_PATTERN = (
    rf"(?:"
    rf"(?:^|(?<=[.!?]\s)){FOR_NO_REASON_IDIOM_PATTERN}"
    rf"{FOR_NO_REASON_AT_ALL_PATTERN}(?:\s*,)?"
    rf"|(?<=,\s){FOR_NO_REASON_IDIOM_PATTERN}(?!\s*,)"
    rf"(?!\s+at\s+all\b\s*,){FOR_NO_REASON_AT_ALL_PATTERN}"
    rf"|{FOR_NO_REASON_IDIOM_PATTERN}{FOR_NO_REASON_AT_ALL_PATTERN}"
    rf"(?:\s*,)?{FOR_NO_REASON_INVERSION_PATTERN}"
    rf")"
)
_FOR_NO_REASON_EITHER_OR_IDIOM_RE: re.Pattern[str] | None = None
_FOR_NO_REASON_EITHER_OR_TAIL_RE: re.Pattern[str] | None = None
# "For no reason go and either cancel or book" / "For no reason go ahead and
# either cancel or reschedule" / "For no reason try and either cancel or
# book" put a proceed-serial between the idiom and "either". The for-no-reason
# gap already accepts "go and" / "come and" / "go ahead" / "go through with" /
# "try and", but "either" is not a gap token, so that conjunction never reaches
# the keyword. /execute performed the refused action ("For no reason go and
# either cancel or book" cancelled; "For no reason go and either cancel or
# reschedule" rescheduled; "For no reason go and either cancel or book a new
# appointment" booked). The for-no-reason either/or scan does not own this:
# those serials are not its bridge. "For no reason try to either cancel or
# book" stays on that scan ("try to" is the bridge; "try and" is not). A comma
# after "either", or "please" before the serial, is an aside ("For no reason
# go and either, please cancel", "For no reason, please go and either cancel
# or reschedule"). A comma between the serial and "either" stays affirmative
# ("For no reason go ahead, either cancel or book", "For no reason go, and
# either cancel"). "For no reason go and either cancel" without "or"/"nor"
# still executes. Subject-first ("For no reason I will go and either cancel
# or book") and "can"/"could" stay executable. Clause-final "cancel for no
# reason" and parenthetical "I will, for no reason, go and either cancel or
# book" stay affirmative. "And for no reason go and either cancel or book"
# stays executable: the base without "either" is not a sentence-initial
# prohibition. Nested "ask them to go and either" and "going to go and
# either" are not this scan. "go and try to" is not this serial. "Under no
# circumstances go and either" is the prohibitive serial scan. Not a suffix
# scan. Do not add these serials to the for-no-reason either/or bridge. Do
# not add "either" to the for-no-reason gap. Do not fold this into the
# prohibitive-serial head. Do not fast-reject on bare "either", bare "or",
# bare "nor", bare "reason", bare "go", bare "come", bare "try", or bare
# "and".
_FOR_NO_REASON_SERIAL_EITHER_OR_IDIOM_RE: re.Pattern[str] | None = None
_FOR_NO_REASON_SERIAL_EITHER_OR_TAIL_RE: re.Pattern[str] | None = None
# "Don't you dare either cancel or book" / "How dare you either cancel or
# reschedule" / "I wouldn't dare to either cancel or book" put "either"
# between the dare head and the action. The dare head ends at "dare" / "to" /
# "and", and "either" is not a gap token, so the existing dare conjunction
# never reaches the keyword. /execute performed the refused action ("Don't
# you dare either cancel or book" cancelled; "Don't you dare either cancel
# or reschedule" rescheduled; "Don't you dare either cancel or book a new
# appointment" booked). The not-either-or scan does not own this: "dare"
# sits between the negation and "either". "I daren't either cancel or book"
# is that scan, because "daren't" is a negation prefix and dare(?!\w) does
# not match it. A comma after "either", or "please" before "either", is an
# aside ("Don't you dare either, please cancel", "Don't you dare, please
# either cancel or reschedule"). A comma or em dash with no "please" is
# still the rebuke ("Don't you dare, either cancel", "Don't you dare—either
# cancel"), same as "Don't you dare—cancel". "I dare to either cancel or
# book", "I dare you to either cancel or book", and "Would you dare either
# cancel or book" have no negation. "Don't you dare me to either" and
# "I don't dare you to either" are not this head. "go and" / "come and" /
# "go ahead" / "go through with" / "try and" are not this bridge: they are
# the dare-serial either/or scan. Not a suffix scan. Do not add "either" to
# the dare gap. Do not add "dare" to NEGATION_PREFIX_PATTERN. Do not fold
# this into the not-either-or, speech-act, prohibitive, or for-no-reason
# scans. Do not fold the serial scan into this head. Do not fast-reject on
# bare "dare", bare "either", bare "or", or bare "nor".
_DARE_EITHER_OR_HEAD_RE: re.Pattern[str] | None = None
_DARE_EITHER_OR_TAIL_RE: re.Pattern[str] | None = None
# "Don't you dare go and either cancel or book" / "Don't you dare go ahead
# and either cancel or reschedule" / "Don't you dare try and either cancel
# or book" put a proceed-serial between the dare head and "either". The dare
# head ends at "dare" / "to" / "and", and the dare gap already accepts
# "go and" / "come and" / "go ahead" / "go through with" / "try and", but
# "either" is not a gap token, so that conjunction never reaches the keyword.
# /execute performed the refused action ("Don't you dare go and either cancel
# or book" cancelled; "Don't you dare go and either cancel or reschedule"
# rescheduled; "Don't you dare go and either cancel or book a new
# appointment" booked). The dare either/or scan does not own this: those
# serials are not its bridge. "Don't you dare try to either cancel or book"
# stays on that scan ("try to" is the bridge; "try and" is not). A comma
# after "either", or "please" before the serial, is an aside ("Don't you
# dare go and either, please cancel", "Don't you dare, please go and either
# cancel or reschedule"). A comma between the serial and "either" stays
# affirmative ("Don't you dare go ahead, either cancel or book", "Don't you
# dare go, and either cancel"). "Don't you dare go and either cancel" without
# "or"/"nor" still executes. "Don't you dare me to go and either" and
# "I don't dare say go and either" are not this head. Nested "ask them to go
# and either" is not this scan. Not a suffix scan. Do not add these serials
# to the dare either/or bridge. Do not add "either" to the dare gap. The
# prohibitive serial either/or scan and the for-no-reason serial either/or
# scan reuse the proceed-serial below and do not share this head. Do not
# fast-reject on bare "dare", bare "either", bare "or", bare "nor", bare
# "go", bare "come", bare "try", or bare "and".
DARE_SERIAL_EITHER_OR_PATTERN = (
    rf"(?:"
    rf"(?:try|trying)(?!\w)(?:\s+{NEGATION_GAP_TOKEN_PATTERN}){{0,3}}\s+and(?!\w)"
    rf"|go(?:ing)?(?!\w)\s+ahead(?!\w)"
    rf"(?:\s+(?:and(?!\w)|to(?!\w)|with(?!\w)"
    rf"(?:\s+{GO_AHEAD_DETERMINER_PATTERN}(?!\w))?))?"
    rf"|go(?:ing)?(?!\w)\s+through\s+with(?!\w)"
    rf"(?:\s+{GO_AHEAD_DETERMINER_PATTERN}(?!\w))?"
    rf"|(?:go|come)(?!\w)\s+and(?!\w)"
    rf")"
)
_DARE_SERIAL_EITHER_OR_HEAD_RE: re.Pattern[str] | None = None
_DARE_SERIAL_EITHER_OR_TAIL_RE: re.Pattern[str] | None = None
# "The cancellation is out of the question" and "It's out of the question to
# cancel" are refusals. The idiom itself is the prohibition, so it does not
# belong in NEGATION_EMPHASIS_PATTERN or NEGATION_PREFIX_PATTERN: "not" /
# "never" / "n't" immediately before it, and "I don't think it's out of the
# question", invert it back into an executable request. Bare "Out of the
# question, please cancel" is an aside. "not just" / "isn't just" stay
# refusals ("not merely"). Do not fast-reject on bare "question".
OUT_OF_THE_QUESTION_PATTERN = r"out\s+of\s+the\s+question(?!\w)"
OUT_OF_THE_QUESTION_FLIP_DEGREE_PATTERN = (
    r"(?:absolutely|completely|totally|entirely|really|quite|always|ever|even|"
    r"so\s+much|at\s+all|in\s+the\s+(?:least|slightest)(?:\s+bit)?)"
)
OUT_OF_THE_QUESTION_COPULA_ADVERB_PATTERN = (
    r"(?:absolutely|completely|totally|entirely|just|simply|really|quite|"
    r"clearly|now|still|also|definitely|even|plainly|utterly|only)"
)
OUT_OF_THE_QUESTION_COPULA_PATTERN = (
    r"(?:is|are|was|were|seems?|appears?|remains?|looks|"
    r"(?:seems?|appears?|looks)\s+to\s+be|"
    r"(?:would|will|shall|should)\s+be|"
    r"isn't|aren't|wasn't|weren't)"
)
PROHIBITIVE_FORWARD_PREFIX_PATTERN = (
    rf"(?:{NO_CIRCUMSTANCES_IN_WHICH_PREFIX_PATTERN}|"
    rf"{UNDER_NO_CIRCUMSTANCES_PREFIX_PATTERN}|"
    rf"{FOR_NO_REASON_PREFIX_PATTERN})"
)
# Optional nested "VERB (object) to" before try-and / go-ahead / go-through-with.
# To-taking bridges keep the existing 0-3 generic gaps. Delegated/let verbs use
# the delegated gap, which will not skip past "to", so "ask them to try and"
# attaches while "ask them to wait, please cancel" stays mixed-message executable.
# Optional be/been after the first "to" covers "going to be asking them to try
# and cancel" / "going to be going ahead"; trailing hedges cover "going to
# really ask them to try and cancel". "able" is not a delegated verb, so
# "going to be able to try and cancel" does not use this nest.
NEGATION_NESTED_TO_COMPLEMENT_INNER_PATTERN = (
    rf"(?:(?:{INTENT_BRIDGE_TO_TAKING_VERB_PATTERN})"
    rf"(?:\s+{NEGATION_GAP_TOKEN_PATTERN}){{0,3}}\s+to"
    rf"{NEGATION_TRAILING_ADVERB_PATTERN}"
    rf"{NEGATION_OPTIONAL_BE_WITH_ADVERBS_PATTERN}"
    rf"(?:\s+(?:{NEGATION_DELEGATED_VERB_PATTERN}|let|allow|permit)"
    rf"(?:\s+{NEGATION_DELEGATED_GAP_TOKEN_PATTERN}){{0,6}}\s+to)?"
    rf"|(?:{NEGATION_DELEGATED_VERB_PATTERN}|let|allow|permit)"
    rf"(?:\s+{NEGATION_DELEGATED_GAP_TOKEN_PATTERN}){{0,6}}\s+to)"
)
NEGATION_NESTED_TO_COMPLEMENT_PREFIX_PATTERN = (
    rf"(?:{NEGATION_NESTED_TO_COMPLEMENT_INNER_PATTERN}\s+)?"
)
# Determiners/prepositions that may sit between a negated want/need verb and its
# noun object. Arbitrary content words are intentionally excluded so mixed
# phrases like "I don't want Tuesday, please cancel" keep the affirmative action.
DIRECT_OBJECT_PRE_NOUN_PATTERN = (
    rf"(?:"
    rf"(?:{DIRECT_OBJECT_ARTICLE_PATTERN}\s+)"
    rf"|(?:(?:for|of)\s+(?:{DIRECT_OBJECT_ARTICLE_PATTERN}\s+)?)"
    rf"|(?:(?:my|our|your|his|her|their)\s+)"
    rf")"
)
OPERATIONAL_NEGATION_VERB_PATTERN = (
    r"(?:process|processes|processed|proceed|proceeds|proceeded|"
    r"initiate|initiates|initiated|submit|submits|submitted|start|starts|started|"
    r"begin|begins|began|begun|handle|handles|handled|complete|completes|completed|"
    r"perform|performs|performed)"
)
# "I'm not calling to cancel" / "Don't call to cancel" / "I'm not here to
# cancel" say the contact is not for that action. These heads are not
# intent-bridge verbs, and "to" is excluded from the generic gap, so the
# keyword stayed live and /execute cancelled, rescheduled, or booked.
# Optional "to" before the head covers "Please tell them not to call to
# cancel". A comma or "please" still starts a new clause ("I'm not calling,
# please cancel"). Do not add these heads to
# INTENT_BRIDGE_TO_TAKING_VERB_PATTERN.
# "I'm not calling to either cancel or book" puts "either" after that
# purpose "to". "either" is not a gap token, so the purpose-to scan never
# reached the keyword and /execute cancelled, rescheduled, or booked.
# A comma after "either" is an aside ("I'm not calling to either, please
# cancel"). Do not add "either" to the generic gap.
NEGATION_PURPOSE_HEAD_PATTERN = (
    r"(?:calling|calls|called|call|"
    r"phoning|phones|phoned|phone|"
    r"writing|writes|wrote|write|"
    r"emailing|emails|emailed|email|"
    r"texting|texts|texted|text|"
    r"messaging|messages|messaged|message|"
    r"contacting|contacts|contacted|contact|"
    r"coming|comes|came|come|"
    r"visiting|visits|visited|visit|"
    r"reaching\s+out|"
    r"here|there)"
)
# Optional correlative after a purpose-to head. Keep it off the generic gap
# so "Either cancel or reschedule" stays a choice.
NEGATION_PURPOSE_EITHER_PATTERN = r"(?:\s+either(?!\w)(?!\s*,))?"
NEGATION_TARGET_GAP_PATTERN = (
    r"(?:"
    r"(?:"
    r"\s+to"
    # Colloquial contractions of "want to" / "going to", with optional hedges.
    # Also "gonna/wanna try to/and cancel" and "gonna/wanna go ahead and/to/with
    # cancel", which the bare contraction path cannot reach because it expects
    # the action keyword immediately after. Nested "gonna/wanna ask them to
    # (try and / go ahead / go and / come and) cancel" needs the same
    # delegated/to-taking complement as the non-contraction path; "to" is
    # excluded from delegated gaps, so the bare contraction cannot skip from
    # "gonna" to "cancel".
    # Optional be/been after gonna/wanna covers "gonna be asking them to cancel"
    # / "gonna be trying to cancel"; trailing hedges cover "gonna really cancel"
    # / "gonna really have them cancel" / "gonna be really asking". "able" is
    # not a bridge verb, so "gonna be able to cancel" stays a help request.
    rf"|(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+(?:wanna|gonna)"
    rf"{NEGATION_TRAILING_ADVERB_PATTERN}"
    rf"{NEGATION_OPTIONAL_BE_WITH_ADVERBS_PATTERN}"
    rf"(?:"
    rf"\s+{NEGATION_NESTED_TO_COMPLEMENT_INNER_PATTERN}"
    rf"(?:"
    rf"\s+(?:try|trying)(?:\s+{NEGATION_GAP_TOKEN_PATTERN}){{0,3}}\s+(?:to|and)"
    rf"|"
    rf"\s+go(?:ing)?\s+ahead"
    rf"(?:\s+(?:and|to|with(?:\s+{GO_AHEAD_DETERMINER_PATTERN})?))?"
    rf"|"
    rf"\s+go(?:ing)?\s+through\s+with(?:\s+{GO_AHEAD_DETERMINER_PATTERN})?"
    rf"|"
    rf"\s+{GO_AND_COME_AND_PATTERN}"
    rf")?"
    rf"|"
    rf"\s+(?:{NEGATION_DELEGATED_VERB_PATTERN}|let|allow|permit)"
    rf"(?:\s+{NEGATION_DELEGATED_GAP_TOKEN_NO_COMMA_PATTERN}){{1,6}}"
    rf"|"
    rf"\s+(?:try|trying)(?:\s+{NEGATION_GAP_TOKEN_PATTERN}){{0,3}}\s+(?:to|and)"
    rf"|"
    rf"\s+go(?:ing)?\s+ahead"
    rf"(?:\s+(?:and|to|with(?:\s+{GO_AHEAD_DETERMINER_PATTERN})?))?"
    rf"|"
    rf"\s+go(?:ing)?\s+through\s+with(?:\s+{GO_AHEAD_DETERMINER_PATTERN})?"
    rf"|"
    rf"\s+{GO_AND_COME_AND_PATTERN}"
    rf"|"
    rf"\s+{NEGATION_PURPOSE_HEAD_PATTERN}"
    rf"(?:\s+{NEGATION_SAME_CLAUSE_GAP_TOKEN_NO_COMMA_PATTERN}){{0,4}}"
    rf"\s+to"
    rf"{NEGATION_PURPOSE_EITHER_PATTERN}"
    rf")?"
    rf"|(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}"
    rf"(?:\s+{NEGATION_BE_AUXILIARY_PATTERN})?\s+"
    rf"{INTENT_BRIDGE_TO_TAKING_VERB_PATTERN}"
    rf"(?:\s+{NEGATION_GAP_TOKEN_PATTERN}){{0,3}}\s+to"
    # Nested "going/want/about to have/let/make them cancel" has no second "to".
    # "I'm not going to ask them to cancel" already works via the second "to",
    # and "I'm not gonna have them cancel" already works via the contraction
    # path, but "to" is excluded from delegated gaps so the generic to-path
    # cannot skip from "going to have them" to "cancel". Optional object gaps
    # reuse the no-to delegated shape; "have to cancel" still uses the second
    # "to", and mixed "have them wait, please cancel" stays executable.
    # Optional be/been after that "to" covers "going to be asking them to
    # cancel" / "going to be having them cancel". Trailing hedges cover
    # "going to really cancel" / "going to really have them cancel" /
    # "going to be really asking". After be, a to-taking verb covers
    # "going to be really trying to cancel" the same way "gonna be really
    # trying" already does. Keep be bound to a delegated/to-taking verb so
    # "going to be able to cancel" does not gain a new match here.
    rf"{NEGATION_TRAILING_ADVERB_PATTERN}"
    rf"(?:"
    rf"(?:\s+(?:{NEGATION_BE_AUXILIARY_PATTERN}{NEGATION_TRAILING_ADVERB_PATTERN}\s+)?"
    rf"(?:{NEGATION_DELEGATED_VERB_PATTERN}|let|allow|permit)"
    rf"(?:"
    rf"(?:\s+{NEGATION_DELEGATED_GAP_TOKEN_PATTERN}){{0,6}}\s+to"
    rf"|"
    rf"(?:\s+{NEGATION_DELEGATED_GAP_TOKEN_NO_COMMA_PATTERN}){{1,6}}"
    rf"))"
    rf"|"
    rf"(?:\s+{NEGATION_BE_AUXILIARY_PATTERN}{NEGATION_TRAILING_ADVERB_PATTERN}\s+"
    rf"{INTENT_BRIDGE_TO_TAKING_VERB_PATTERN}"
    rf"(?:\s+{NEGATION_GAP_TOKEN_PATTERN}){{0,3}}\s+to)"
    rf")?"
    # Colloquial "try and cancel" is synonymous with already-handled "try to cancel".
    # Nested "hoping/looking/going to try and cancel" needs the same to-taking
    # bridge before try-and; the generic to-path only accepts "to", so "try and"
    # never attached. Delegated "ask/tell/have them to try and cancel" needs the
    # same nested prefix; "to" is excluded from delegated gaps, so the generic
    # delegated path stops at "to try" instead of the action keyword.
    rf"|(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}"
    rf"(?:\s+{NEGATION_BE_AUXILIARY_PATTERN})?\s+"
    rf"{NEGATION_NESTED_TO_COMPLEMENT_PREFIX_PATTERN}"
    rf"{NEGATION_TRAILING_ADVERB_PATTERN}"
    r"(?:try|trying)"
    rf"(?:\s+{NEGATION_GAP_TOKEN_PATTERN}){{0,3}}\s+and"
    # "go ahead and/to/with" and "go through with" are proceed-to-action idioms,
    # not a generic "go". Nested "hoping/looking/going to go ahead and cancel"
    # needs the same to-taking bridge before the idiom; progressive
    # "going ahead/through with" is the same shape as already-handled "trying".
    # Delegated "ask/tell/allow them to go ahead/through with" uses the same
    # nested prefix as try-and.
    rf"|(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}"
    rf"(?:\s+{NEGATION_BE_AUXILIARY_PATTERN})?\s+"
    rf"{NEGATION_NESTED_TO_COMPLEMENT_PREFIX_PATTERN}"
    rf"{NEGATION_TRAILING_ADVERB_PATTERN}"
    r"(?:go(?:ing)?\s+ahead"
    rf"(?:\s+(?:and|to|with(?:\s+{GO_AHEAD_DETERMINER_PATTERN})?))?"
    rf"|go(?:ing)?\s+through\s+with(?:\s+{GO_AHEAD_DETERMINER_PATTERN})?)"
    # "go and" / "come and" are the bare form of that idiom. Same nested
    # prefix so "going to go and" / "ask them to come and" attach, while a
    # comma or an extra word before "and" does not.
    rf"|(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
    rf"{NEGATION_NESTED_TO_COMPLEMENT_PREFIX_PATTERN}"
    rf"{NEGATION_TRAILING_ADVERB_PATTERN}"
    rf"{GO_AND_COME_AND_PATTERN}"
    rf"|(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}"
    rf"(?:\s+{NEGATION_BE_AUXILIARY_PATTERN})?"
    rf"\s+{NEGATION_DELEGATED_VERB_PATTERN}"
    r"(?:"
    rf"(?:\s+{NEGATION_DELEGATED_GAP_TOKEN_PATTERN}){{0,6}}"
    rf"{NEGATION_EMPHASIS_PATTERN}(?:,?\s+to|\s+please\s+to)"
    rf"|"
    rf"(?:\s+{NEGATION_DELEGATED_GAP_TOKEN_NO_COMMA_PATTERN}){{0,6}}"
    rf"{NEGATION_EMPHASIS_PATTERN}"
    r")"
    rf"|\s+{OPERATIONAL_NEGATION_VERB_PATTERN}"
    r"(?:"
    rf"(?:\s+{NEGATION_SAME_CLAUSE_GAP_TOKEN_PATTERN}){{0,6}}\s+to"
    rf"|"
    rf"(?:\s+{NEGATION_SAME_CLAUSE_GAP_TOKEN_NO_COMMA_PATTERN}){{0,6}}"
    r")"
    rf"|\s+(?:let|allow|permit)"
    r"(?:"
    rf"(?:\s+{NEGATION_DELEGATED_GAP_TOKEN_PATTERN}){{1,6}}"
    rf"{NEGATION_EMPHASIS_PATTERN}(?:,?\s+to|\s+please\s+to)"
    rf"|"
    rf"(?:\s+{NEGATION_DELEGATED_GAP_TOKEN_NO_COMMA_PATTERN}){{1,6}}"
    rf"{NEGATION_EMPHASIS_PATTERN}"
    r")"
    rf"|(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}"
    rf"(?:\s+{NEGATION_BE_AUXILIARY_PATTERN})?"
    rf"(?:\s+only)?"
    rf"(?:\s+to)?"
    rf"\s+{NEGATION_PURPOSE_HEAD_PATTERN}"
    rf"(?:\s+{NEGATION_SAME_CLAUSE_GAP_TOKEN_NO_COMMA_PATTERN}){{0,4}}"
    rf"\s+to"
    rf"{NEGATION_PURPOSE_EITHER_PATTERN}"
    r")"
    rf"{NEGATION_TRAILING_ADVERB_PATTERN}"
    r")?"
)
ACTION_CHOICE_CONJUNCTION_PATTERN = r"(?:\s*,?\s+(?:or|nor|and)\s+)"
SAME_INTENT_CONJUNCTION_PATTERN = r"(?:\s*,?\s+(?:or|and|nor)\s+)"
NEGATED_OBJECT_GAP_PATTERN = (
    rf"(?:\s+(?!(?:or|nor|and)\b){NEGATION_GAP_TOKEN_PATTERN})*"
)
INFORMATIONAL_CANCELLATION_PATTERN = (
    r"\bcancellation\s+(?:polic(?:y|ies)|fees?|rules?|terms?|details?|info|information)\b"
    r"|(?:\b(?:what(?:'s|\s+(?:is|are))|how(?:\s+does)?|where\s+can\s+i\s+find|"
    r"can\s+you\s+explain|could\s+you\s+explain|please\s+explain|"
    r"tell\s+me\s+about|do\s+you\s+have|is\s+there|when\s+is)\b"
    r"(?:\s+[a-z0-9']+){0,6}\s+cancellation\s+"
    r"(?:process(?:es)?|procedures?|steps?|instructions?|deadlines?|windows?|"
    r"requirements?|options?|works?)\b)"
)
INFORMATIONAL_ACTION_CONTEXT_PREFIX = (
    r"(?:"
    r"what(?:'s|\s+is)|what\s+are|where\s+can\s+i\s+find|"
    r"can\s+you\s+(?:tell|show)\s+me|could\s+you\s+(?:tell|show)\s+me|"
    r"please\s+(?:tell|show)\s+me|tell\s+me|"
    r"please\s+explain|can\s+you\s+explain|could\s+you\s+explain"
    r")"
)
INFORMATIONAL_ACTION_NOUN_PATTERN = (
    r"(?:process(?:es)?|procedures?|steps?|instructions?|requirements?|options?)"
)


def _normalize_route_text(text: str) -> str:
    """Normalize chat text so appositive punctuation does not break negation."""
    normalized = text.strip().lower()
    # Unwrap markdown code spans/fences of any length (`not`, ``not``, ```not```)
    # before leftover lone backticks are treated as apostrophes (don`t -> don't).
    normalized = re.sub(r"`+([^`]+)`+", r" \1 ", normalized)
    # Translate apostrophe lookalikes before NFKC: NFKC would turn acute accent
    # (don´t) into space+combining acute, which later Mn stripping breaks into
    # "don t" and loses negation.
    normalized = normalized.translate(APOSTROPHE_TRANSLATION)
    # Compatibility-normalize so fullwidth Latin (ｎｏｔ / ｃａｎｃｅｌ) and
    # fullwidth punctuation from IME/CJK paste fold to ASCII before matching.
    normalized = unicodedata.normalize("NFKC", normalized)
    # Strip HTML/XML tags from rich-text/email paste before leftover <> marks are
    # spaced out; otherwise <b>not</b> becomes "b not /b" and breaks negation.
    normalized = re.sub(r"</?[a-z][a-z0-9]*(?:\s[^>]*)?/?>", " ", normalized)
    # Treat grouping/quote marks like surrounding words so negation can span them.
    # Include ASCII angle brackets used for email-style appositives, European
    # guillemets, low-9 quotes, and CJK corner/lenticular/angle brackets
    # (including halfwidth forms that NFKC folds into these code points).
    normalized = re.sub(
        r"[()\[\]{}\"\u201c\u201d\u201e\u201a\u201f"
        r"\u00ab\u00bb\u2039\u203a<>"
        r"\u3008\u3009\u300a\u300b\u300c\u300d\u300e\u300f"
        r"\u3010\u3011\u3014\u3015\u3016\u3017]",
        " ",
        normalized,
    )
    # Strip markdown emphasis so forms like *not* / _not_ / ~~not~~ still negate.
    normalized = re.sub(r"[*_~]+", " ", normalized)
    # Soft hyphens are invisible line-break markers inside words; strip so
    # "can\u00adcel" still matches "cancel". That can also glue "do\u00adnot" into
    # "donot", which is treated as a negation prefix synonym below.
    # Remaining Unicode format chars (Cf) from copy/paste (ZWSP, LRM/RLM, bidi
    # isolates/embeddings, BOM, etc.) are replaced with spaces so
    # "do not\u200ecancel" stays a negated phrase instead of gluing the action
    # keyword past the negation boundary.
    # Combining/enclosing marks (Mn/Me), including variation selectors, are
    # folded away after NFD so "do not\u0301 cancel" / "do not\ufe0f cancel"
    # still negate and affirmative "can\u0301cel" still matches.
    normalized = normalized.replace("\u00ad", "")
    normalized = unicodedata.normalize("NFD", normalized)
    normalized = "".join(
        " " if unicodedata.category(ch) == "Cf" else ch
        for ch in normalized
        if unicodedata.category(ch) not in {"Mn", "Me"}
    )
    # Ellipses (ASCII and unicode) are pauses, not tokens.
    normalized = re.sub(r"\.{2,}|\u2026", " ", normalized)
    # Convert slash-joined phrases like Sarah/my assistant into separate tokens.
    normalized = re.sub(r"(?<=[a-z0-9])/(?=[a-z0-9])", " ", normalized)
    normalized = re.sub(r"\s/\s", " ", normalized)
    # Convert dash/colon/semicolon appositives to commas so comma-bridge rules apply.
    # Keep hyphenated names (Mary-Jane) and clock times (3:30).
    # Include figure dash, en/em dashes, horizontal bar, minus, and ASCII --.
    normalized = re.sub(
        r"\s*[\u2012\u2013\u2014\u2015\u2212]+\s*",
        ", ",
        normalized,
    )
    normalized = re.sub(r"\s*--+\s*", ", ", normalized)
    normalized = re.sub(r"\s+-\s+", ", ", normalized)
    normalized = re.sub(r"[:;](?!\d)\s*", ", ", normalized)
    return re.sub(r"\s+", " ", normalized).strip()


def _keyword_pattern(keyword: str) -> str:
    return rf"(?<!\w){re.escape(keyword)}(?!\w)"


def _action_keywords() -> tuple[str, ...]:
    return tuple(keyword for keywords in INTENT_KEYWORDS.values() for keyword in keywords)


def _action_keyword_alternation() -> str:
    return "|".join(
        _keyword_pattern(keyword)
        for keyword in sorted(_action_keywords(), key=len, reverse=True)
    )


def _serial_action_list_tail_patterns(
    action_keyword_pattern: str,
) -> tuple[str, str]:
    """Tails after the first negated action in a mixed-action list.

    Comma lists already worked: "Don't cancel, book, or reschedule". A
    repeated coordinator did not: "Don't cancel or book or reschedule"
    stopped after the second keyword, so the last action stayed live and
    mixed scores preferred reschedule. Keep the same comma prefix, and
    allow one or more or/nor/and conjuncts. A later "please" clause still
    starts a new request ("Don't cancel or book, please reschedule").
    """
    return (
        rf"(?:\s*,\s*{action_keyword_pattern})*"
        rf"(?:\s*,?\s+(?:or|nor|and)\s+{action_keyword_pattern})+",
        rf"(?:\s*,\s*{action_keyword_pattern}){{2,}}",
    )


def _has_informational_action_context(text: str, keyword: str) -> bool:
    keyword_pattern = _keyword_pattern(keyword)
    return (
        re.search(
            rf"\bhow\s+(?:do|can|could|should|would)\s+i\s+{keyword_pattern}",
            text,
        )
        is not None
        or re.search(rf"\bhow\s+to\s+{keyword_pattern}", text) is not None
        or re.search(
            rf"\b(?:can|could)\s+you\s+(?:tell|show)\s+me\s+how\s+to\s+"
            rf"{keyword_pattern}",
            text,
        )
        is not None
        or re.search(
            rf"\bplease\s+(?:tell|show)\s+me\s+how\s+to\s+{keyword_pattern}",
            text,
        )
        is not None
        or re.search(
            rf"\b{INFORMATIONAL_ACTION_CONTEXT_PREFIX}\b"
            rf"(?:\s+[a-z0-9']+){{0,8}}\s+"
            rf"{INFORMATIONAL_ACTION_NOUN_PATTERN}"
            rf"(?:\s+[a-z0-9']+){{0,5}}\s+(?:to|for)\s+{keyword_pattern}",
            text,
        )
        is not None
        or re.search(
            rf"\b{INFORMATIONAL_ACTION_CONTEXT_PREFIX}\b"
            rf"(?:\s+[a-z0-9']+){{0,8}}\s+"
            rf"{INFORMATIONAL_ACTION_NOUN_PATTERN}"
            rf"(?:\s+[a-z0-9']+){{0,5}}\s+{keyword_pattern}",
            text,
        )
        is not None
    )


def _unless_clause_spans(text: str) -> tuple[tuple[int, int], ...]:
    spans: list[tuple[int, int]] = []
    for match in re.finditer(r"(?<!\w)unless\b", text):
        after_unless = text[match.end() :]
        boundary = re.search(r"(?:[.;!?]|,\s*(?:then|please|but|and|or)\b)", after_unless)
        end = match.end() + boundary.start() if boundary else len(text)
        spans.append((match.start(), end))

    return tuple(spans)


def _has_unless_condition_context(text: str, keyword: str) -> bool:
    keyword_matches = tuple(re.finditer(_keyword_pattern(keyword), text))
    if not keyword_matches:
        return False

    unless_spans = _unless_clause_spans(text)
    return bool(unless_spans) and all(
        any(start <= match.start() and match.end() <= end for start, end in unless_spans)
        for match in keyword_matches
    )


def _is_ignored_keyword_context(text: str, intent: str, keyword: str) -> bool:
    if _has_informational_action_context(text, keyword):
        return True

    if _has_unless_condition_context(text, keyword):
        return True

    return (
        intent == "cancel"
        and keyword == "cancellation"
        and re.search(INFORMATIONAL_CANCELLATION_PATTERN, text) is not None
    )


def _has_negated_belief_before_keyword(text: str, keyword: str) -> bool:
    keyword_pattern = _keyword_pattern(keyword)
    if re.search(
        rf"(?<!\w){NEGATION_PREFIX_PATTERN}"
        rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
        r"(?:think|believe|feel|suppose|expect)"
        rf"(?:\s+{NEGATION_GAP_TOKEN_PATTERN}){{0,4}}\s+"
        r"(?:need|needs|needed|want|wants|wanted|should|would|have|has|had|"
        r"ought|reason|reasons)"
        rf"(?:\s+to)?\s+{keyword_pattern}",
        text,
    ):
        return True

    return (
        re.search(
            rf"(?<!\w){NEGATION_PREFIX_PATTERN}"
            rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
            r"(?:think|believe|feel|suppose|expect)"
            rf"(?:\s+{NEGATION_GAP_TOKEN_PATTERN}){{0,5}}\s+"
            rf"{keyword_pattern}(?:\s+{NEGATION_GAP_TOKEN_PATTERN}){{0,3}}\s+"
            r"(?:is|are|will\s+be|would\s+be)\s+needed\b",
            text,
        )
        is not None
    )


def _has_negated_direct_object_before_keyword(text: str, keyword: str) -> bool:
    return (
        re.search(
            rf"(?<!\w){NEGATION_PREFIX_PATTERN}"
            rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
            rf"{DIRECT_OBJECT_NEGATION_VERB_PATTERN}\s+"
            rf"{DIRECT_OBJECT_PRE_NOUN_PATTERN}"
            rf"{_keyword_pattern(keyword)}",
            text,
        )
        is not None
    )


def _has_no_intent_noun_before_keyword(text: str, keyword: str) -> bool:
    return (
        re.search(
            rf"(?<!\w){NO_INTENT_NOUN_DETERMINER_PATTERN}\s+{NO_INTENT_NOUN_PATTERN}"
            rf"(?:\s+{NEGATION_GAP_TOKEN_PATTERN}){{0,3}}\s+"
            rf"(?:to|for)\s+(?:{DIRECT_OBJECT_ARTICLE_PATTERN}\s+)?"
            rf"{_keyword_pattern(keyword)}",
            text,
        )
        is not None
    )


def _has_speech_act_refusal_marker(text: str) -> bool:
    return (
        "refus" in text
        or "declin" in text
        or "forbid" in text
        or "forbade" in text
    )


def _speech_act_from_complement(text: str, end: int) -> bool:
    """True when the speech-act complement is "from", which can take a noun."""
    return re.search(r"(?<!\w)from$", text[:end].rstrip()) is not None


def _speech_act_verb_is_negated(text: str, verb_start: int) -> bool:
    """True when refuse/decline/forbid is itself under a negation or inability."""
    before = text[:verb_start]
    if re.search(
        rf"(?<!\w){NEGATION_PREFIX_PATTERN}"
        rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}"
        rf"{NEGATION_TARGET_GAP_PATTERN}"
        rf"(?:(?:\s+{SPEECH_ACT_REFUSAL_SUBJECT_PRONOUN_PATTERN})"
        rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}"
        rf"|(?:\s+{NEGATION_BE_AUXILIARY_PATTERN}"
        rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}})?\s+able\s+to"
        rf")?\s+$",
        before,
    ):
        return True

    if re.search(
        rf"(?<!\w){NEGATION_PREFIX_PATTERN}"
        rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
        r"(?:think|believe|feel|suppose|expect)"
        rf"(?:\s+{NEGATION_GAP_TOKEN_PATTERN}){{0,4}}\s+"
        r"(?:need|needs|needed|want|wants|wanted|should|would|have|has|had|"
        r"ought|reason|reasons)"
        rf"(?:\s+to)?\s+$",
        before,
    ):
        return True

    return (
        re.search(
            rf"(?<!\w)(?:can't|cannot|can\s+not|unable|not\s+able)"
            rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}"
            rf"\s+(?:to\s+)?$",
            before,
        )
        is not None
        or re.search(
            rf"(?<!\w)not(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
            rf"(?:able|unable)(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+to\s+$",
            before,
        )
        is not None
    )


def _speech_act_refusal_tails(text: str) -> tuple[tuple[str, bool], ...]:
    if not _has_speech_act_refusal_marker(text):
        return ()

    tails: list[tuple[str, bool]] = []
    for match in re.finditer(
        rf"(?<!\w){SPEECH_ACT_REFUSAL_PREFIX_PATTERN}",
        text,
    ):
        tail = text[match.end() :]
        # "please cancel, god forbid" has nothing after the verb. Skip before
        # the negation-prefix search, which is expensive on a long prefix.
        if not re.search(r"[a-z]", tail):
            continue
        if _speech_act_verb_is_negated(text, match.start()):
            continue
        tails.append((tail, _speech_act_from_complement(text, match.end())))
    return tuple(tails)


def _unnegated_speech_act_verb_ends(text: str) -> tuple[int, ...]:
    """End offsets of refuse/decline/forbid verbs that are not themselves negated."""
    if not _has_speech_act_refusal_marker(text):
        return ()

    ends: list[int] = []
    for match in re.finditer(
        rf"(?<!\w){SPEECH_ACT_REFUSAL_VERB_PATTERN}(?!\w)",
        text,
    ):
        if not re.search(r"[a-z]", text[match.end() :]):
            continue
        if _speech_act_verb_is_negated(text, match.start()):
            continue
        ends.append(match.end())
    return tuple(ends)


def _has_speech_act_noun_object_refusal(text: str, keyword: str) -> bool:
    keyword_pattern = _keyword_pattern(keyword)
    determiner = SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN
    for end in _unnegated_speech_act_verb_ends(text):
        if re.search(
            rf"^(?:\s+{determiner})?\s+{keyword_pattern}",
            text[end:],
        ):
            return True
    return False


def _has_speech_act_refusal_before_keyword(text: str, keyword: str) -> bool:
    keyword_pattern = _keyword_pattern(keyword)
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    for tail, allow_determiner in _speech_act_refusal_tails(text):
        noun = determiner if allow_determiner else ""
        if re.search(
            rf"^{NEGATION_TRAILING_ADVERB_PATTERN}{NEGATION_TARGET_GAP_PATTERN}"
            rf"\s+{noun}{keyword_pattern}",
            tail,
        ):
            return True

    return _has_speech_act_noun_object_refusal(text, keyword)


def _has_speech_act_noun_object_conjunction(
    text: str,
    keyword: str,
    previous_keywords: Iterable[str],
    conjunction_pattern: str,
) -> bool:
    ends = _unnegated_speech_act_verb_ends(text)
    if not ends:
        return False

    keyword_pattern = _keyword_pattern(keyword)
    determiner = SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN
    object_prefix = rf"(?:\s+{determiner})?"
    for end in ends:
        tail = text[end:]
        for previous_keyword in previous_keywords:
            if previous_keyword == keyword:
                continue

            if re.search(
                rf"^{object_prefix}\s+{_keyword_pattern(previous_keyword)}"
                rf"{NEGATED_OBJECT_GAP_PATTERN}"
                rf"{conjunction_pattern}"
                rf"(?:{determiner}\s+)?"
                rf"{keyword_pattern}",
                tail,
            ):
                return True

    return False


def _has_speech_act_refused_conjunction(
    text: str,
    keyword: str,
    previous_keywords: Iterable[str],
    conjunction_pattern: str,
) -> bool:
    if _has_speech_act_noun_object_conjunction(
        text,
        keyword,
        previous_keywords,
        conjunction_pattern,
    ):
        return True

    tails = _speech_act_refusal_tails(text)
    if not tails:
        return False

    keyword_pattern = _keyword_pattern(keyword)
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    for tail, allow_determiner in tails:
        noun = determiner if allow_determiner else ""
        for previous_keyword in previous_keywords:
            if previous_keyword == keyword:
                continue

            if re.search(
                rf"^{NEGATION_TRAILING_ADVERB_PATTERN}{NEGATION_TARGET_GAP_PATTERN}\s+"
                rf"{noun}{_keyword_pattern(previous_keyword)}"
                rf"{conjunction_pattern}{noun}{keyword_pattern}",
                tail,
            ):
                return True

            if re.search(
                rf"^{NEGATION_TRAILING_ADVERB_PATTERN}{NEGATION_TARGET_GAP_PATTERN}\s+"
                rf"{noun}{_keyword_pattern(previous_keyword)}"
                rf"{NEGATED_OBJECT_GAP_PATTERN}"
                rf"{conjunction_pattern}{noun}{keyword_pattern}",
                tail,
            ):
                return True

    return False


def _has_speech_act_noun_object_action_list(text: str, keyword: str) -> bool:
    ends = _unnegated_speech_act_verb_ends(text)
    if not ends:
        return False

    determiner = SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN
    action_keyword_pattern = (
        rf"(?:(?:{determiner}\s+)?(?:{_action_keyword_alternation()}))"
    )
    list_tail_patterns = _serial_action_list_tail_patterns(action_keyword_pattern)
    keyword_pattern = _keyword_pattern(keyword)
    object_prefix = rf"(?:\s+{determiner})?"
    for end in ends:
        tail = text[end:]
        for previous_keyword in _action_keywords():
            if previous_keyword == keyword:
                continue

            for list_tail_pattern in list_tail_patterns:
                match = re.search(
                    rf"^{object_prefix}\s+{_keyword_pattern(previous_keyword)}"
                    rf"(?P<tail>{list_tail_pattern})",
                    tail,
                )
                if match is not None and re.search(keyword_pattern, match.group("tail")):
                    return True

    return False


def _has_speech_act_refused_action_list(text: str, keyword: str) -> bool:
    if _has_speech_act_noun_object_action_list(text, keyword):
        return True

    tails = _speech_act_refusal_tails(text)
    if not tails:
        return False

    keyword_pattern = _keyword_pattern(keyword)
    plain_action_keyword_pattern = rf"(?:{_action_keyword_alternation()})"
    noun_action_keyword_pattern = (
        rf"(?:(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
        rf"(?:{_action_keyword_alternation()}))"
    )
    for tail, allow_determiner in tails:
        action_keyword_pattern = (
            noun_action_keyword_pattern
            if allow_determiner
            else plain_action_keyword_pattern
        )
        noun = (
            rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
            if allow_determiner
            else ""
        )
        list_tail_patterns = _serial_action_list_tail_patterns(
            action_keyword_pattern
        )
        for previous_keyword in _action_keywords():
            if previous_keyword == keyword:
                continue

            for list_tail_pattern in list_tail_patterns:
                match = re.search(
                    rf"^{NEGATION_TRAILING_ADVERB_PATTERN}"
                    rf"{NEGATION_TARGET_GAP_PATTERN}\s+"
                    rf"{noun}{_keyword_pattern(previous_keyword)}"
                    rf"(?P<tail>{list_tail_pattern})",
                    tail,
                )
                if match is not None and re.search(keyword_pattern, match.group("tail")):
                    return True

    return False


def _has_prohibitive_idiom_marker(text: str) -> bool:
    """Fast reject before the standalone prohibitive-idiom scan.

    "circumstance" covers singular and plural. "no account", "no means",
    "no way", "no condition", "no event", "no case", "no time", "no
    point", "no occasion", "no terms", "no grounds", "no pretext",
    "no pretense", "no pretence", "no consideration", "no respect",
    "no sense", "no manner", "no wise", "no fashion", "no form", "no degree",
    "no extent", "no stretch", and "no stage" are tighter than
    "account", "means", "way", "condition", "event", "case", "time",
    "point", "occasion", "terms", "grounds", "pretext", "pretense",
    "pretence", "consideration", "respect", "sense", "manner", "wise",
    "fashion", "form", "degree", "extent", "stretch", or "stage", which show up in unrelated
    text. "no condition" also covers the plural "no conditions". "no event",
    "no case", "no time", "no point", "no stage", and "no occasion" are the singular
    prohibitions; "events", "cases", "times", "points", "stages", and "occasions"
    still contain those substrings but the pattern keeps a word boundary.
    "no terms" and "no grounds" are the plural prohibitions; singular "no
    term" and "no ground" do not contain them. "case", "time", "point",
    "occasion", "terms", "grounds", "pretext", "pretense", "pretence", and
    "consideration" alone are too common
    ("in case", "at the time", "point" inside "appointment", "on this
    occasion", "cancellation terms", "on the grounds", "grounds" inside
    "playgrounds" / "backgrounds", "under the pretext", "under the
    pretense", "on this pretence", "under consideration", and "on
    consideration"). "no time" also
    occurs in "in no time"
    (very soon); the pattern still requires "at". "no point" also occurs in
    "there's no point"; the pattern still requires "at". "at no point in
    time" and "at no point of time" reuse this "no point" marker. The
    continuation is only the frozen "in time" or "of time" on "at no
    point", not "in the process", "whatsoever", plural "points"/"times",
    or "at this/that/some/any/one point in time" / "point of time". Do
    not fast-reject on bare "point" or bare "time".
    "no occasion" also
    occurs in "there's no occasion" and "I have no occasion"; the pattern
    still requires "on". "no terms" also occurs in "I have no terms" and
    "no grounds" also occurs in "I have no grounds"; the pattern still
    requires "on" or "under". "no pretext" is the singular prohibition;
    plural "no pretexts" contains that substring, but the pattern keeps a
    word boundary. "no pretext" also occurs in "I have no pretext" and
    "there is no pretext"; the pattern still requires "on" or "under".
    "no pretense" and "no pretence" are the singular prohibitions for the
    two spellings; neither spelling is a substring of the other. Plural
    "no pretenses" / "no pretences" contain those substrings, but the
    pattern keeps a word boundary. Both also occur in "I have no pretense"
    and "there is no pretence"; the pattern still requires "on" or "under".
    "no consideration" is the singular prohibition; plural "no
    considerations" contains that substring, but the pattern keeps a word
    boundary. "no consideration" also occurs in "I have no consideration"
    and "there is no consideration"; the pattern still requires "on" or
    "under". "no respect" is the singular prohibition; plural "no
    respects" contains that substring, but the pattern keeps a word
    boundary. "no respect" also occurs in "I have no respect" and "there
    is no respect"; the pattern still requires "in". Do not fast-reject
    on bare "respect" ("with respect", "in this respect", "respectfully").
    "no sense" is the singular prohibition; plural "no senses" contains
    that substring, but the pattern keeps a word boundary. "no sense" also
    occurs in "it makes no sense", "I have no sense", and "there is no
    sense"; the pattern still requires "in". Do not fast-reject on bare
    "sense" ("makes sense", "common sense", "in a sense", "in this sense",
    "nonsense"). "no manner" is the singular prohibition; plural "no
    manners" contains that substring, but the pattern keeps a word
    boundary. "no manner" also occurs in "I have no manner", "there is no
    manner", and "by no manner of means". Bare "no manner" still requires
    "in", except the separate "by no manner of means" alternative. "By no
    manner" without "of means", plural "by no manners of means", and "by
    any manner of means" are not that alternative. Do not add a fast reject
    beyond "no manner". Do not fast-reject on bare "manner" ("in a manner",
    "in this manner", "manners"). "no wise" is the singular prohibition; "no
    wiser" and "no wises" contain that substring, but the pattern keeps a
    word boundary. "no wise" also occurs in "I have no wise" and "there is
    no wise"; the pattern still requires "in". Do not fast-reject on bare
    "wise" ("otherwise", "likewise", "unwise", "clockwise"). "no fashion"
    is the singular prohibition; plural "no fashions" and "no fashionable"
    contain that substring, but the pattern keeps a word boundary. "no
    fashion" also occurs in "I have no fashion" and "there is no fashion";
    the pattern still requires "in". Do not fast-reject on bare "fashion"
    ("fashionable", "old-fashioned", "in a fashion", "in this fashion").
    "no form" is the marker for "in no form or/and/nor fashion". Bare
    "in no form" without that conjunction, plural "no forms", and "no
    formal" / "no format" / "no formula" / "no formation" contain that
    substring, but the pattern keeps the conjunction and a word boundary.
    "no form" also occurs in "I'm in no form" and "I have no form"; the
    pattern still requires "in" plus or/and/nor fashion. Do not
    fast-reject on bare "form". Do not treat "in any form or fashion",
    "in no fashion or form", or "in no way, shape, or fashion" as this
    idiom. "by no manner of means" uses the existing "no manner" marker; do not
    add another fast reject, and do not treat that phrase as "in no
    fashion" or as bare "by no manner". "no stretch" is the marker for
    "by no stretch of the imagination". Bare "by no stretch" without
    "of the imagination", plural "no stretches", and "no stretching"
    contain that substring, but the pattern keeps the gap and a word
    boundary. "no stretch" also occurs in "I have no stretch"; the
    pattern still requires "by" and "of the imagination". Do not
    fast-reject on bare "stretch" ("home stretch", "stretching"). Do not
    treat "by any stretch of the imagination" or "in/on/under/for no
    stretch of the imagination" as this idiom. "no stage" is the singular
    prohibition for "at no stage"; plural "no stages" contains that
    substring, but the pattern keeps a word boundary. "no stage" also
    occurs in "I have no stage" and "there is no stage"; the pattern still
    requires "at". Do not fast-reject on bare "stage" ("at this stage",
    "at the stage", "staging"). Do not treat "at any stage", "at this
    stage", "in/on/under/by/for no stage", or bare "for no stage" as this
    idiom. "no degree" is the singular prohibition for "in no degree";
    plural "no degrees" contains that substring, but the pattern keeps a
    word boundary. "no degree" also occurs in "I have no degree" and
    "there is no degree"; the pattern still requires "in". Do not
    fast-reject on bare "degree" ("to some degree", "to a degree", "third
    degree"). Do not treat "in any degree", "to some degree", "to a
    degree", "to no degree", "on/by/for no degree", or bare "for no
    degree" as this idiom. "no extent" is the singular prohibition for
    "to no extent"; plural "no extents" contains that substring, but the
    pattern keeps a word boundary. "no extent" also occurs in "I have no
    extent" and "there is no extent"; the pattern still requires "to". Do
    not fast-reject on bare "extent" ("to some extent", "to an extent",
    "to the extent"). Do not treat "to any extent", "to some extent", "to
    an extent", "in/on/by/for no extent", or bare "for no extent" as this
    idiom. "in no way, shape, or form", "in no way, shape, and form", and
    "in no way, shape, nor form" reuse this "no way" marker. Do not
    fast-reject on bare "shape" or bare "form", and do not treat "in no
    shape", "in no shape or form", "in no shape and form", "in no shape
    nor form", "in any way, shape, or form", "in any way, shape, and
    form", or bare "no way, shape, or form" / "no way, shape, and form" /
    "no way, shape, nor form" as that list. Do not fold "in no shape", "under no obligation", "on no basis",
    or "on no score" into this marker. "for no reason" is the
    forward-only prohibition. Bare "no
    reason" is the noun path ("I have no reason to cancel") and must not
    force this scan. Do not fast-reject on "for no pretext", "for no
    pretense", "for no pretence", or "for no consideration": those phrases
    are manner, not this prohibition. Do not fast-reject on bare
    "pretense", bare "pretence", bare "consideration", bare "respect",
    bare "sense", bare "manner", bare "wise", bare "fashion", bare
    "form", bare "degree", bare "extent", bare "stretch", or bare "stage".
    "dead body" is the marker for "over my dead body". "dead bodies" is the
    marker for "over our dead bodies"; "bodies" does not contain "body".
    The pattern still requires "over my" or "over our". Do not fast-reject
    on bare "dead" ("deadline", "cancellation deadline") or bare "body"
    ("somebody"). Do not treat "over your/his/her/their dead body" or
    "over the/a dead body" as this idiom: "I will cancel over your dead
    body" stays an affirmative threat.
    """
    return (
        "circumstance" in text
        or "no account" in text
        or "no means" in text
        or "no way" in text
        or "no condition" in text
        or "no event" in text
        or "no case" in text
        or "no time" in text
        or "no point" in text
        or "no occasion" in text
        or "no terms" in text
        or "no grounds" in text
        or "no pretext" in text
        or "no pretense" in text
        or "no pretence" in text
        or "no consideration" in text
        or "no respect" in text
        or "no sense" in text
        or "no manner" in text
        or "no wise" in text
        or "no fashion" in text
        or "no form" in text
        or "no degree" in text
        or "no extent" in text
        or "no stretch" in text
        or "no stage" in text
        or "for no reason" in text
        or "dead body" in text
        or "dead bodies" in text
    )


def _prohibitive_forward_prefix_rests(text: str, idiom_end: int) -> tuple[str, ...]:
    """Prefix tails that may sit between a prohibitive idiom and its action.

    "under no circumstances should you" is auxiliary-first. "there are no
    circumstances in which I want" is subject-first, and only that idiom ends
    at which/where. Applying the subject-first tail to every idiom would
    change "Under no circumstances I will cancel".
    """
    inversion_rest = (
        rf"{UNDER_NO_CIRCUMSTANCES_INVERSION_PATTERN}"
        r"(?:\s+ever\b)?"
        rf"{NEGATION_EMPHASIS_PATTERN}"
    )
    if re.search(r"(?:which|where)\b(?:\s*,)?\s*$", text[:idiom_end]):
        return (
            rf"{NEGATION_EMPHASIS_PATTERN}"
            rf"{NO_CIRCUMSTANCES_IN_WHICH_SUBJECT_PATTERN}{inversion_rest}",
            inversion_rest,
        )

    return (inversion_rest,)


def _under_no_circumstances_forward_attaches(text: str, idiom_end: int) -> bool:
    """True when the idiom negates an action that follows it."""
    tail = text[idiom_end:]
    keyword_pattern = rf"(?:{_action_keyword_alternation()})"
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    for prefix_rest in _prohibitive_forward_prefix_rests(text, idiom_end):
        if re.search(
            rf"^{prefix_rest}{NEGATION_TARGET_GAP_PATTERN}\s+{determiner}{keyword_pattern}",
            tail,
        ):
            return True

        if re.search(
            rf"^{prefix_rest}"
            rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
            rf"{DIRECT_OBJECT_NEGATION_VERB_PATTERN}\s+"
            rf"{DIRECT_OBJECT_PRE_NOUN_PATTERN}"
            rf"{keyword_pattern}",
            tail,
        ):
            return True

    return False


def _under_no_circumstances_suffix_applies(text: str, idiom_end: int) -> bool:
    """True when a preceding keyword, not a following word, owns the idiom.

    Clause-final "cancel under no circumstances" refuses cancel. A following
    action ("under no circumstances reschedule") is a forward refusal. Other
    following words ("under no circumstances wait") leave the earlier action
    executable.
    """
    if _under_no_circumstances_forward_attaches(text, idiom_end):
        return False

    rest = re.sub(r"^[\s,;:.!?]+", "", text[idiom_end:])
    if not rest:
        return True

    return re.match(r"(?:please|but|however|instead|yet)\b", rest) is not None


def _has_under_no_circumstances_after_keyword(text: str, keyword: str) -> bool:
    """True when the idiom follows the keyword in the same clause.

    "I will cancel under no circumstances" refuses the keyword. A later action
    the idiom attaches to stays the forward target, so "Please cancel, under
    no circumstances reschedule" keeps cancel.
    """
    keyword_pattern = _keyword_pattern(keyword)
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    action_keyword_pattern = rf"(?:{determiner}(?:{_action_keyword_alternation()}))"
    gap = rf"(?:\s+{UNDER_NO_CIRCUMSTANCES_SUBJECT_TOKEN_PATTERN}){{0,3}}"
    list_bridge = (
        rf"(?:(?:\s*,\s*{action_keyword_pattern})*"
        rf"\s*,?\s+(?:or|nor|and)\s+{action_keyword_pattern}"
        rf"|(?:\s*,\s*{action_keyword_pattern})+)"
    )
    patterns = (
        rf"{keyword_pattern}{gap}\s*,?\s+(?P<idiom>{PROHIBITIVE_IDIOM_PATTERN})",
        rf"{keyword_pattern}(?P<mid>{list_bridge}){gap}\s*,?\s+"
        rf"(?P<idiom>{PROHIBITIVE_IDIOM_PATTERN})",
    )
    for pattern in patterns:
        for match in re.finditer(pattern, text):
            if not _under_no_circumstances_suffix_applies(text, match.end("idiom")):
                continue
            return True

    return False


def _has_under_no_circumstances_before_keyword(text: str, keyword: str) -> bool:
    if not _has_prohibitive_idiom_marker(text):
        return False

    keyword_pattern = _keyword_pattern(keyword)
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    if re.search(
        rf"(?<!\w){PROHIBITIVE_FORWARD_PREFIX_PATTERN}"
        rf"{NEGATION_TARGET_GAP_PATTERN}\s+{determiner}{keyword_pattern}",
        text,
    ):
        return True

    if re.search(
        rf"(?<!\w){PROHIBITIVE_FORWARD_PREFIX_PATTERN}"
        rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
        rf"{DIRECT_OBJECT_NEGATION_VERB_PATTERN}\s+"
        rf"{DIRECT_OBJECT_PRE_NOUN_PATTERN}"
        rf"{keyword_pattern}",
        text,
    ):
        return True

    return _has_under_no_circumstances_after_keyword(text, keyword)


def _has_under_no_circumstances_conjunction(
    text: str,
    keyword: str,
    previous_keywords: Iterable[str],
    conjunction_pattern: str,
) -> bool:
    if not _has_prohibitive_idiom_marker(text):
        return False

    keyword_pattern = _keyword_pattern(keyword)
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    for previous_keyword in previous_keywords:
        if previous_keyword == keyword:
            continue

        if re.search(
            rf"(?<!\w){PROHIBITIVE_FORWARD_PREFIX_PATTERN}"
            rf"{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{_keyword_pattern(previous_keyword)}"
            rf"{conjunction_pattern}{determiner}{keyword_pattern}",
            text,
        ):
            return True

        if re.search(
            rf"(?<!\w){PROHIBITIVE_FORWARD_PREFIX_PATTERN}"
            rf"{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{_keyword_pattern(previous_keyword)}"
            rf"{NEGATED_OBJECT_GAP_PATTERN}"
            rf"{conjunction_pattern}"
            rf"{determiner}{keyword_pattern}",
            text,
        ):
            return True

    return False


def _has_under_no_circumstances_action_list(text: str, keyword: str) -> bool:
    if not _has_prohibitive_idiom_marker(text):
        return False

    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    action_keyword_pattern = rf"(?:{determiner}(?:{_action_keyword_alternation()}))"
    list_tail_patterns = _serial_action_list_tail_patterns(action_keyword_pattern)
    keyword_pattern = _keyword_pattern(keyword)
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        for list_tail_pattern in list_tail_patterns:
            for match in re.finditer(
                rf"(?<!\w){PROHIBITIVE_FORWARD_PREFIX_PATTERN}"
                rf"{NEGATION_TARGET_GAP_PATTERN}\s+"
                rf"{determiner}{_keyword_pattern(previous_keyword)}"
                rf"(?P<tail>{list_tail_pattern})",
                text,
            ):
                if re.search(keyword_pattern, match.group("tail")):
                    return True

    return False


def _has_dare_refusal_marker(text: str) -> bool:
    return "dare" in text


def _has_dare_refusal_before_keyword(text: str, keyword: str) -> bool:
    if not _has_dare_refusal_marker(text):
        return False

    keyword_pattern = _keyword_pattern(keyword)
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    if re.search(
        rf"(?<!\w){DARE_REFUSAL_HEAD_PATTERN}"
        rf"{NEGATION_TARGET_GAP_PATTERN}\s+{determiner}{keyword_pattern}",
        text,
    ):
        return True

    return (
        re.search(
            rf"(?<!\w){DARE_REFUSAL_HEAD_PATTERN}"
            rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
            rf"{DIRECT_OBJECT_NEGATION_VERB_PATTERN}\s+"
            rf"{DIRECT_OBJECT_PRE_NOUN_PATTERN}"
            rf"{keyword_pattern}",
            text,
        )
        is not None
    )


def _has_dare_refusal_conjunction(
    text: str,
    keyword: str,
    previous_keywords: Iterable[str],
    conjunction_pattern: str,
) -> bool:
    if not _has_dare_refusal_marker(text):
        return False

    keyword_pattern = _keyword_pattern(keyword)
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    for previous_keyword in previous_keywords:
        if previous_keyword == keyword:
            continue

        if re.search(
            rf"(?<!\w){DARE_REFUSAL_HEAD_PATTERN}"
            rf"{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{_keyword_pattern(previous_keyword)}"
            rf"{conjunction_pattern}{determiner}{keyword_pattern}",
            text,
        ):
            return True

        if re.search(
            rf"(?<!\w){DARE_REFUSAL_HEAD_PATTERN}"
            rf"{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{_keyword_pattern(previous_keyword)}"
            rf"{NEGATED_OBJECT_GAP_PATTERN}"
            rf"{conjunction_pattern}"
            rf"{determiner}{keyword_pattern}",
            text,
        ):
            return True

    return False


def _has_dare_refusal_action_list(text: str, keyword: str) -> bool:
    if not _has_dare_refusal_marker(text):
        return False

    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    action_keyword_pattern = rf"(?:{determiner}(?:{_action_keyword_alternation()}))"
    list_tail_patterns = _serial_action_list_tail_patterns(action_keyword_pattern)
    keyword_pattern = _keyword_pattern(keyword)
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        for list_tail_pattern in list_tail_patterns:
            for match in re.finditer(
                rf"(?<!\w){DARE_REFUSAL_HEAD_PATTERN}"
                rf"{NEGATION_TARGET_GAP_PATTERN}\s+"
                rf"{determiner}{_keyword_pattern(previous_keyword)}"
                rf"(?P<tail>{list_tail_pattern})",
                text,
            ):
                if re.search(keyword_pattern, match.group("tail")):
                    return True

    return False


def _out_of_the_question_clause(text: str) -> str:
    return re.split(r"[.!?]\s+|,\s+", text)[-1]


def _out_of_the_question_idiom_is_negated(text: str, idiom_start: int) -> bool:
    """True when this occurrence is denied, so the action stays executable.

    "It's not out of the question to cancel" and "I don't think it's out of
    the question to cancel" keep cancel. A comma or sentence break ends the
    clause, so "Don't cancel, it's out of the question to reschedule" still
    refuses reschedule. "not just" does not flip: the idiom stays a refusal.
    """
    clause = _out_of_the_question_clause(text[:idiom_start])
    degree = OUT_OF_THE_QUESTION_FLIP_DEGREE_PATTERN
    if re.search(
        rf"(?:(?:\bno\s+longer\b|\bnot\b|\bnever\b|\bhardly\b|\bscarcely\b|"
        rf"\bbarely\b)|n't)"
        rf"(?:\s+{degree}){{0,2}}(?:\s+be)?\s*$",
        clause,
    ):
        return True

    return (
        re.search(
            rf"(?<!\w)(?:(?:i|we|you|they|he|she)\s+)?"
            rf"(?:do|does|did|will|would|should|shall|must)?\s*"
            rf"(?:not\b|never\b|don't|dont|doesn't|doesnt|didn't|didnt|"
            rf"won't|wont|wouldn't|wouldnt|shouldn't|shouldnt)"
            rf"(?:\s+{degree}){{0,2}}\s+"
            rf"(?:think|believe|feel|suppose|expect|consider)\b",
            clause,
        )
        is not None
    )


def _out_of_the_question_forward_span(tail: str) -> str | None:
    """Text of the refused action after the idiom, if one is attached.

    "to cancel" and "that we should cancel" attach. "please cancel" does not,
    with or without a comma. A following "or"/"and" list is the same refusal.
    "to not cancel" does not attach here; the plain "not cancel" path owns it.
    """
    sentence = re.split(r"[.!?]\s+", tail, maxsplit=1)[0]
    alternation = _action_keyword_alternation()
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    gap = (
        r"(?!(?:to|but|however|instead|yet|please|not|never)\b)"
        rf"(?!{alternation})"
        r"[a-z0-9']+(?:[.-][a-z0-9']+)*"
    )
    adverb = OUT_OF_THE_QUESTION_COPULA_ADVERB_PATTERN
    head = (
        rf"^(?:\s+(?:{adverb})){{0,2}}"
        rf"(?:\s+for(?:\s+{gap}){{1,3}})?"
        rf"\s+(?:to|that)"
        rf"(?:\s+(?:i|we|you|they|he|she|someone|anyone))?"
        rf"(?:\s+(?:should|would|will|shall|must|do|does))?"
        rf"(?:\s+(?:{adverb})){{0,2}}"
        rf"(?:\s+{gap}){{0,4}}"
        rf"\s+{determiner}(?:{alternation})"
    )
    match = re.match(head, sentence)
    if match is None:
        bare = (
            rf"^(?:\s*,)?"
            rf"(?!\s*please\b)"
            rf"(?:\s+(?:{adverb})){{0,2}}"
            rf"\s+{determiner}(?:{alternation})"
        )
        match = re.match(bare, sentence)
        if match is None:
            return None

    span = match.group(0)
    conjunction = (
        rf"(?:"
        rf"\s*,?\s+(?:or|nor|and)\s+(?:to\s+)?{determiner}(?:{alternation})"
        rf"|\s*,\s+{determiner}(?:{alternation})"
        rf")+"
    )
    conjunction_match = re.match(conjunction, sentence[match.end() :])
    if conjunction_match is not None:
        span += conjunction_match.group(0)
    return span


def _out_of_the_question_object_keyword(before: str) -> str | None:
    """Noun a judging verb puts out of the question, with no copula.

    "I consider the cancellation out of the question" refuses cancellation.
    "I won't consider the cancellation out of the question" is handled earlier,
    because "won't consider" negates the idiom. "think" / "call" here are not
    the "to cancel" forward path.
    """
    clause = _out_of_the_question_clause(before)
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    verb = (
        r"(?:considering|considered|considers|consider|"
        r"finding|finds|found|find|"
        r"deemed|deems|deem|"
        r"calling|called|calls|call|"
        r"regarding|regards|regarded|regard|"
        r"thinking|thinks|thought|think|"
        r"believing|believes|believed|believe)"
    )
    match = re.search(
        rf"(?<!\w){verb}\s+{determiner}(?P<kw>{_action_keyword_alternation()})"
        rf"(?:\s+{OUT_OF_THE_QUESTION_COPULA_ADVERB_PATTERN}){{0,2}}\s*$",
        clause,
    )
    if match is None:
        return None
    return match.group("kw")


def _out_of_the_question_backward_keyword(before: str) -> str | None:
    """Action noun/verb the copula attaches to the idiom ("cancellation is")."""
    clause = _out_of_the_question_clause(before)
    alternation = _action_keyword_alternation()
    gap = (
        r"(?!(?:to|but|however|instead|yet|please|not|never)\b)"
        r"(?!(?:is|are|was|were|seem|seems|appear|appears|remain|remains|"
        r"looks|would|will|shall|should)\b)"
        rf"(?!{alternation})"
        r"[a-z0-9']+(?:[.-][a-z0-9']+)*"
    )
    match = re.search(
        rf"(?P<kw>{alternation})"
        rf"(?:\s+{gap}){{0,3}}"
        rf"(?:'s|\s+{OUT_OF_THE_QUESTION_COPULA_PATTERN})"
        rf"(?:\s+(?:not|never))?"
        rf"(?:\s+{OUT_OF_THE_QUESTION_COPULA_ADVERB_PATTERN}){{0,2}}"
        rf"\s*$",
        clause,
    )
    if match is None:
        return None
    return match.group("kw")


def _has_out_of_the_question_refusal(text: str, keyword: str) -> bool:
    if "out of the question" not in text:
        return False

    keyword_pattern = _keyword_pattern(keyword)
    for match in re.finditer(rf"(?<!\w){OUT_OF_THE_QUESTION_PATTERN}", text):
        if _out_of_the_question_idiom_is_negated(text, match.start()):
            continue

        backward = _out_of_the_question_backward_keyword(text[: match.start()])
        if backward is not None and re.fullmatch(keyword_pattern, backward):
            return True

        obj = _out_of_the_question_object_keyword(text[: match.start()])
        if obj is not None and re.fullmatch(keyword_pattern, obj):
            return True

        span = _out_of_the_question_forward_span(text[match.end() :])
        if span is not None and re.search(keyword_pattern, span) is not None:
            return True

    return False


def _has_for_the_world_inversion_before_keyword(text: str, keyword: str) -> bool:
    """True for "Not/Never for the world would I <action>".

    Emphasis owns "Don't for the world cancel" and "I would not for the world
    cancel". Inversion puts an auxiliary and subject between the idiom and the
    action. A comma after the idiom is an aside. "can" and "could" are not
    auxiliaries here.
    """
    if "for the world" not in text:
        return False

    if (
        re.search(
            r"(?<!\w)(?:not|never)(?!\w)(?:\s*,\s*)?\s*for\s+the\s+world(?!\w)"
            r"(?!\s*,)\s+(?:should|would|will|shall|must|do|does|did|am|is|are|"
            r"was|were)(?!\w)",
            text,
        )
        is None
    ):
        return False

    keyword_pattern = _keyword_pattern(keyword)
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    prefix = FOR_THE_WORLD_INVERSION_PREFIX_PATTERN
    if re.search(
        rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+{determiner}{keyword_pattern}",
        text,
    ):
        return True

    if re.search(
        rf"(?<!\w){prefix}"
        rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
        rf"{DIRECT_OBJECT_NEGATION_VERB_PATTERN}\s+"
        rf"{DIRECT_OBJECT_PRE_NOUN_PATTERN}"
        rf"{keyword_pattern}",
        text,
    ):
        return True

    action_keyword_pattern = rf"(?:{determiner}(?:{_action_keyword_alternation()}))"
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        previous_pattern = _keyword_pattern(previous_keyword)
        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}{determiner}{keyword_pattern}",
            text,
        ):
            return True

        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{NEGATED_OBJECT_GAP_PATTERN}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}"
            rf"{determiner}{keyword_pattern}",
            text,
        ):
            return True

    list_tail_patterns = (
        rf"(?:\s*,\s*{action_keyword_pattern})*"
        rf"\s*,?\s+(?:or|nor|and)\s+{action_keyword_pattern}",
        rf"(?:\s*,\s*{action_keyword_pattern}){{2,}}",
    )
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        for list_tail_pattern in list_tail_patterns:
            for match in re.finditer(
                rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
                rf"{determiner}{_keyword_pattern(previous_keyword)}"
                rf"(?P<tail>{list_tail_pattern})",
                text,
            ):
                if re.search(keyword_pattern, match.group("tail")):
                    return True

    return False


def _has_for_a_moment_inversion_before_keyword(text: str, keyword: str) -> bool:
    """True for "Not/Never for a moment would I <action>".

    Emphasis owns "Don't for a moment cancel" and "I would not for a moment
    cancel". Inversion puts an auxiliary and subject between the idiom and the
    action. A comma after the idiom is an aside. "can" and "could" are not
    auxiliaries here. Clause-final "cancel for a moment" is not this scan.
    """
    if "for a moment" not in text:
        return False

    if (
        re.search(
            r"(?<!\w)(?:not|never)(?!\w)(?:\s*,\s*)?\s*for\s+a\s+moment(?!\w)"
            r"(?!\s*,)\s+(?:should|would|will|shall|must|do|does|did|am|is|are|"
            r"was|were)(?!\w)",
            text,
        )
        is None
    ):
        return False

    keyword_pattern = _keyword_pattern(keyword)
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    prefix = FOR_A_MOMENT_INVERSION_PREFIX_PATTERN
    if re.search(
        rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+{determiner}{keyword_pattern}",
        text,
    ):
        return True

    if re.search(
        rf"(?<!\w){prefix}"
        rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
        rf"{DIRECT_OBJECT_NEGATION_VERB_PATTERN}\s+"
        rf"{DIRECT_OBJECT_PRE_NOUN_PATTERN}"
        rf"{keyword_pattern}",
        text,
    ):
        return True

    action_keyword_pattern = rf"(?:{determiner}(?:{_action_keyword_alternation()}))"
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        previous_pattern = _keyword_pattern(previous_keyword)
        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}{determiner}{keyword_pattern}",
            text,
        ):
            return True

        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{NEGATED_OBJECT_GAP_PATTERN}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}"
            rf"{determiner}{keyword_pattern}",
            text,
        ):
            return True

    list_tail_patterns = (
        rf"(?:\s*,\s*{action_keyword_pattern})*"
        rf"\s*,?\s+(?:or|nor|and)\s+{action_keyword_pattern}",
        rf"(?:\s*,\s*{action_keyword_pattern}){{2,}}",
    )
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        for list_tail_pattern in list_tail_patterns:
            for match in re.finditer(
                rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
                rf"{determiner}{_keyword_pattern(previous_keyword)}"
                rf"(?P<tail>{list_tail_pattern})",
                text,
            ):
                if re.search(keyword_pattern, match.group("tail")):
                    return True

    return False


def _has_on_your_life_inversion_before_keyword(text: str, keyword: str) -> bool:
    """True for "Not/Never on your/my life would I <action>".

    Emphasis owns "Don't on your life cancel" and "I would not on my life
    cancel". Inversion puts an auxiliary and subject between the idiom and
    the action. A comma after the idiom is an aside. "can" and "could" are
    not auxiliaries here. Clause-final "cancel on your life" is not this scan.
    """
    if "on your life" not in text and "on my life" not in text:
        return False

    if (
        re.search(
            r"(?<!\w)(?:not|never)(?!\w)(?:\s*,\s*)?\s*on\s+(?:your|my)\s+life"
            r"(?!\w)(?!\s*,)\s+(?:should|would|will|shall|must|do|does|did|am|"
            r"is|are|was|were)(?!\w)",
            text,
        )
        is None
    ):
        return False

    keyword_pattern = _keyword_pattern(keyword)
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    prefix = ON_YOUR_LIFE_INVERSION_PREFIX_PATTERN
    if re.search(
        rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+{determiner}{keyword_pattern}",
        text,
    ):
        return True

    if re.search(
        rf"(?<!\w){prefix}"
        rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
        rf"{DIRECT_OBJECT_NEGATION_VERB_PATTERN}\s+"
        rf"{DIRECT_OBJECT_PRE_NOUN_PATTERN}"
        rf"{keyword_pattern}",
        text,
    ):
        return True

    action_keyword_pattern = rf"(?:{determiner}(?:{_action_keyword_alternation()}))"
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        previous_pattern = _keyword_pattern(previous_keyword)
        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}{determiner}{keyword_pattern}",
            text,
        ):
            return True

        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{NEGATED_OBJECT_GAP_PATTERN}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}"
            rf"{determiner}{keyword_pattern}",
            text,
        ):
            return True

    list_tail_patterns = (
        rf"(?:\s*,\s*{action_keyword_pattern})*"
        rf"\s*,?\s+(?:or|nor|and)\s+{action_keyword_pattern}",
        rf"(?:\s*,\s*{action_keyword_pattern}){{2,}}",
    )
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        for list_tail_pattern in list_tail_patterns:
            for match in re.finditer(
                rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
                rf"{determiner}{_keyword_pattern(previous_keyword)}"
                rf"(?P<tail>{list_tail_pattern})",
                text,
            ):
                if re.search(keyword_pattern, match.group("tail")):
                    return True

    return False


def _has_in_a_million_years_inversion_before_keyword(text: str, keyword: str) -> bool:
    """True for "Not/Never in a million years would I <action>".

    Emphasis owns "Don't in a million years cancel" and "I would not in a
    million years cancel". Inversion puts an auxiliary and subject between
    the idiom and the action. A comma after the idiom is an aside. "can"
    and "could" are not auxiliaries here. Clause-final "cancel in a million
    years" is not this scan.
    """
    if "in a million years" not in text:
        return False

    if (
        re.search(
            r"(?<!\w)(?:not|never)(?!\w)(?:\s*,\s*)?\s*in\s+a\s+million\s+years"
            r"(?!\w)(?!\s*,)\s+(?:should|would|will|shall|must|do|does|did|am|"
            r"is|are|was|were)(?!\w)",
            text,
        )
        is None
    ):
        return False

    keyword_pattern = _keyword_pattern(keyword)
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    prefix = IN_A_MILLION_YEARS_INVERSION_PREFIX_PATTERN
    if re.search(
        rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+{determiner}{keyword_pattern}",
        text,
    ):
        return True

    if re.search(
        rf"(?<!\w){prefix}"
        rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
        rf"{DIRECT_OBJECT_NEGATION_VERB_PATTERN}\s+"
        rf"{DIRECT_OBJECT_PRE_NOUN_PATTERN}"
        rf"{keyword_pattern}",
        text,
    ):
        return True

    action_keyword_pattern = rf"(?:{determiner}(?:{_action_keyword_alternation()}))"
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        previous_pattern = _keyword_pattern(previous_keyword)
        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}{determiner}{keyword_pattern}",
            text,
        ):
            return True

        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{NEGATED_OBJECT_GAP_PATTERN}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}"
            rf"{determiner}{keyword_pattern}",
            text,
        ):
            return True

    list_tail_patterns = (
        rf"(?:\s*,\s*{action_keyword_pattern})*"
        rf"\s*,?\s+(?:or|nor|and)\s+{action_keyword_pattern}",
        rf"(?:\s*,\s*{action_keyword_pattern}){{2,}}",
    )
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        for list_tail_pattern in list_tail_patterns:
            for match in re.finditer(
                rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
                rf"{determiner}{_keyword_pattern(previous_keyword)}"
                rf"(?P<tail>{list_tail_pattern})",
                text,
            ):
                if re.search(keyword_pattern, match.group("tail")):
                    return True

    return False


def _has_in_this_lifetime_inversion_before_keyword(text: str, keyword: str) -> bool:
    """True for "Not/Never in this lifetime would I <action>".

    Emphasis owns "Don't in this lifetime cancel" and "I would not in this
    lifetime cancel". Inversion puts an auxiliary and subject between the
    idiom and the action. A comma after the idiom is an aside. "can" and
    "could" are not auxiliaries here. Clause-final "cancel in this
    lifetime" is not this scan.
    """
    if "in this lifetime" not in text:
        return False

    if (
        re.search(
            r"(?<!\w)(?:not|never)(?!\w)(?:\s*,\s*)?\s*in\s+this\s+lifetime"
            r"(?!\w)(?!\s*,)\s+(?:should|would|will|shall|must|do|does|did|am|"
            r"is|are|was|were)(?!\w)",
            text,
        )
        is None
    ):
        return False

    keyword_pattern = _keyword_pattern(keyword)
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    prefix = IN_THIS_LIFETIME_INVERSION_PREFIX_PATTERN
    if re.search(
        rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+{determiner}{keyword_pattern}",
        text,
    ):
        return True

    if re.search(
        rf"(?<!\w){prefix}"
        rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
        rf"{DIRECT_OBJECT_NEGATION_VERB_PATTERN}\s+"
        rf"{DIRECT_OBJECT_PRE_NOUN_PATTERN}"
        rf"{keyword_pattern}",
        text,
    ):
        return True

    action_keyword_pattern = rf"(?:{determiner}(?:{_action_keyword_alternation()}))"
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        previous_pattern = _keyword_pattern(previous_keyword)
        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}{determiner}{keyword_pattern}",
            text,
        ):
            return True

        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{NEGATED_OBJECT_GAP_PATTERN}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}"
            rf"{determiner}{keyword_pattern}",
            text,
        ):
            return True

    list_tail_patterns = (
        rf"(?:\s*,\s*{action_keyword_pattern})*"
        rf"\s*,?\s+(?:or|nor|and)\s+{action_keyword_pattern}",
        rf"(?:\s*,\s*{action_keyword_pattern}){{2,}}",
    )
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        for list_tail_pattern in list_tail_patterns:
            for match in re.finditer(
                rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
                rf"{determiner}{_keyword_pattern(previous_keyword)}"
                rf"(?P<tail>{list_tail_pattern})",
                text,
            ):
                if re.search(keyword_pattern, match.group("tail")):
                    return True

    return False


def _has_for_a_second_inversion_before_keyword(text: str, keyword: str) -> bool:
    """True for "Not/Never for a second would I <action>".

    Emphasis owns "Don't for a second cancel" and "I would not for a second
    cancel". Inversion puts an auxiliary and subject between the idiom and
    the action. A comma after the idiom is an aside. "can" and "could" are
    not auxiliaries here. Clause-final "cancel for a second" is not this scan.
    """
    if "for a second" not in text:
        return False

    if (
        re.search(
            r"(?<!\w)(?:not|never)(?!\w)(?:\s*,\s*)?\s*for\s+a\s+second(?!\w)"
            r"(?!\s*,)\s+(?:should|would|will|shall|must|do|does|did|am|is|are|"
            r"was|were)(?!\w)",
            text,
        )
        is None
    ):
        return False

    keyword_pattern = _keyword_pattern(keyword)
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    prefix = FOR_A_SECOND_INVERSION_PREFIX_PATTERN
    if re.search(
        rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+{determiner}{keyword_pattern}",
        text,
    ):
        return True

    if re.search(
        rf"(?<!\w){prefix}"
        rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
        rf"{DIRECT_OBJECT_NEGATION_VERB_PATTERN}\s+"
        rf"{DIRECT_OBJECT_PRE_NOUN_PATTERN}"
        rf"{keyword_pattern}",
        text,
    ):
        return True

    action_keyword_pattern = rf"(?:{determiner}(?:{_action_keyword_alternation()}))"
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        previous_pattern = _keyword_pattern(previous_keyword)
        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}{determiner}{keyword_pattern}",
            text,
        ):
            return True

        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{NEGATED_OBJECT_GAP_PATTERN}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}"
            rf"{determiner}{keyword_pattern}",
            text,
        ):
            return True

    list_tail_patterns = (
        rf"(?:\s*,\s*{action_keyword_pattern})*"
        rf"\s*,?\s+(?:or|nor|and)\s+{action_keyword_pattern}",
        rf"(?:\s*,\s*{action_keyword_pattern}){{2,}}",
    )
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        for list_tail_pattern in list_tail_patterns:
            for match in re.finditer(
                rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
                rf"{determiner}{_keyword_pattern(previous_keyword)}"
                rf"(?P<tail>{list_tail_pattern})",
                text,
            ):
                if re.search(keyword_pattern, match.group("tail")):
                    return True

    return False


def _has_for_love_or_money_inversion_before_keyword(text: str, keyword: str) -> bool:
    """True for "Not/Never for love or money would I <action>".

    Emphasis owns "Don't for love or money cancel" and "I would not for
    love or money cancel". Inversion puts an auxiliary and subject between
    the idiom and the action. A comma after the idiom is an aside. "can"
    and "could" are not auxiliaries here. Clause-final "cancel for love or
    money" is not this scan.
    """
    if "for love or money" not in text:
        return False

    if (
        re.search(
            r"(?<!\w)(?:not|never)(?!\w)(?:\s*,\s*)?\s*for\s+love\s+or\s+money"
            r"(?!\w)(?!\s*,)\s+(?:should|would|will|shall|must|do|does|did|am|"
            r"is|are|was|were)(?!\w)",
            text,
        )
        is None
    ):
        return False

    keyword_pattern = _keyword_pattern(keyword)
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    prefix = FOR_LOVE_OR_MONEY_INVERSION_PREFIX_PATTERN
    if re.search(
        rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+{determiner}{keyword_pattern}",
        text,
    ):
        return True

    if re.search(
        rf"(?<!\w){prefix}"
        rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
        rf"{DIRECT_OBJECT_NEGATION_VERB_PATTERN}\s+"
        rf"{DIRECT_OBJECT_PRE_NOUN_PATTERN}"
        rf"{keyword_pattern}",
        text,
    ):
        return True

    action_keyword_pattern = rf"(?:{determiner}(?:{_action_keyword_alternation()}))"
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        previous_pattern = _keyword_pattern(previous_keyword)
        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}{determiner}{keyword_pattern}",
            text,
        ):
            return True

        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{NEGATED_OBJECT_GAP_PATTERN}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}"
            rf"{determiner}{keyword_pattern}",
            text,
        ):
            return True

    list_tail_patterns = (
        rf"(?:\s*,\s*{action_keyword_pattern})*"
        rf"\s*,?\s+(?:or|nor|and)\s+{action_keyword_pattern}",
        rf"(?:\s*,\s*{action_keyword_pattern}){{2,}}",
    )
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        for list_tail_pattern in list_tail_patterns:
            for match in re.finditer(
                rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
                rf"{determiner}{_keyword_pattern(previous_keyword)}"
                rf"(?P<tail>{list_tail_pattern})",
                text,
            ):
                if re.search(keyword_pattern, match.group("tail")):
                    return True

    return False


def _has_for_a_minute_inversion_before_keyword(text: str, keyword: str) -> bool:
    """True for "Not/Never for a minute would I <action>".

    Emphasis owns "Don't for a minute cancel" and "I would not for a minute
    cancel". Inversion puts an auxiliary and subject between the idiom and
    the action. A comma after the idiom is an aside. "can" and "could" are
    not auxiliaries here. Clause-final "cancel for a minute" is not this scan.
    """
    if "for a minute" not in text:
        return False

    if (
        re.search(
            r"(?<!\w)(?:not|never)(?!\w)(?:\s*,\s*)?\s*for\s+a\s+minute(?!\w)"
            r"(?!\s*,)\s+(?:should|would|will|shall|must|do|does|did|am|is|are|"
            r"was|were)(?!\w)",
            text,
        )
        is None
    ):
        return False

    keyword_pattern = _keyword_pattern(keyword)
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    prefix = FOR_A_MINUTE_INVERSION_PREFIX_PATTERN
    if re.search(
        rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+{determiner}{keyword_pattern}",
        text,
    ):
        return True

    if re.search(
        rf"(?<!\w){prefix}"
        rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
        rf"{DIRECT_OBJECT_NEGATION_VERB_PATTERN}\s+"
        rf"{DIRECT_OBJECT_PRE_NOUN_PATTERN}"
        rf"{keyword_pattern}",
        text,
    ):
        return True

    action_keyword_pattern = rf"(?:{determiner}(?:{_action_keyword_alternation()}))"
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        previous_pattern = _keyword_pattern(previous_keyword)
        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}{determiner}{keyword_pattern}",
            text,
        ):
            return True

        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{NEGATED_OBJECT_GAP_PATTERN}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}"
            rf"{determiner}{keyword_pattern}",
            text,
        ):
            return True

    list_tail_patterns = (
        rf"(?:\s*,\s*{action_keyword_pattern})*"
        rf"\s*,?\s+(?:or|nor|and)\s+{action_keyword_pattern}",
        rf"(?:\s*,\s*{action_keyword_pattern}){{2,}}",
    )
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        for list_tail_pattern in list_tail_patterns:
            for match in re.finditer(
                rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
                rf"{determiner}{_keyword_pattern(previous_keyword)}"
                rf"(?P<tail>{list_tail_pattern})",
                text,
            ):
                if re.search(keyword_pattern, match.group("tail")):
                    return True

    return False


def _has_on_my_watch_inversion_before_keyword(text: str, keyword: str) -> bool:
    """True for "Not/Never on my watch would I <action>".

    Emphasis owns "Don't on my watch cancel" and "I would not on my watch
    cancel". Inversion puts an auxiliary and subject between the idiom and
    the action. A comma after the idiom is an aside. "can" and "could" are
    not auxiliaries here. Clause-final "cancel on my watch" is not this scan.
    """
    if "on my watch" not in text:
        return False

    if (
        re.search(
            r"(?<!\w)(?:not|never)(?!\w)(?:\s*,\s*)?\s*on\s+my\s+watch(?!\w)"
            r"(?!\s*,)\s+(?:should|would|will|shall|must|do|does|did|am|is|are|"
            r"was|were)(?!\w)",
            text,
        )
        is None
    ):
        return False

    keyword_pattern = _keyword_pattern(keyword)
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    prefix = ON_MY_WATCH_INVERSION_PREFIX_PATTERN
    if re.search(
        rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+{determiner}{keyword_pattern}",
        text,
    ):
        return True

    if re.search(
        rf"(?<!\w){prefix}"
        rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
        rf"{DIRECT_OBJECT_NEGATION_VERB_PATTERN}\s+"
        rf"{DIRECT_OBJECT_PRE_NOUN_PATTERN}"
        rf"{keyword_pattern}",
        text,
    ):
        return True

    action_keyword_pattern = rf"(?:{determiner}(?:{_action_keyword_alternation()}))"
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        previous_pattern = _keyword_pattern(previous_keyword)
        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}{determiner}{keyword_pattern}",
            text,
        ):
            return True

        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{NEGATED_OBJECT_GAP_PATTERN}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}"
            rf"{determiner}{keyword_pattern}",
            text,
        ):
            return True

    list_tail_patterns = (
        rf"(?:\s*,\s*{action_keyword_pattern})*"
        rf"\s*,?\s+(?:or|nor|and)\s+{action_keyword_pattern}",
        rf"(?:\s*,\s*{action_keyword_pattern}){{2,}}",
    )
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        for list_tail_pattern in list_tail_patterns:
            for match in re.finditer(
                rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
                rf"{determiner}{_keyword_pattern(previous_keyword)}"
                rf"(?P<tail>{list_tail_pattern})",
                text,
            ):
                if re.search(keyword_pattern, match.group("tail")):
                    return True

    return False


def _has_for_all_the_tea_in_china_inversion_before_keyword(
    text: str, keyword: str
) -> bool:
    """True for "Not/Never for all the tea in China would I <action>".

    Emphasis owns "Don't for all the tea in China cancel" and "I would not
    for all the tea in China cancel". Inversion puts an auxiliary and subject
    between the idiom and the action. A comma after the idiom is an aside.
    "can" and "could" are not auxiliaries here. Clause-final "cancel for all
    the tea in China" is not this scan.
    """
    if "for all the tea in china" not in text:
        return False

    if (
        re.search(
            r"(?<!\w)(?:not|never)(?!\w)(?:\s*,\s*)?\s*"
            r"for\s+all\s+the\s+tea\s+in\s+china(?!\w)"
            r"(?!\s*,)\s+(?:should|would|will|shall|must|do|does|did|am|is|are|"
            r"was|were)(?!\w)",
            text,
        )
        is None
    ):
        return False

    keyword_pattern = _keyword_pattern(keyword)
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    prefix = FOR_ALL_THE_TEA_IN_CHINA_INVERSION_PREFIX_PATTERN
    if re.search(
        rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+{determiner}{keyword_pattern}",
        text,
    ):
        return True

    if re.search(
        rf"(?<!\w){prefix}"
        rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
        rf"{DIRECT_OBJECT_NEGATION_VERB_PATTERN}\s+"
        rf"{DIRECT_OBJECT_PRE_NOUN_PATTERN}"
        rf"{keyword_pattern}",
        text,
    ):
        return True

    action_keyword_pattern = rf"(?:{determiner}(?:{_action_keyword_alternation()}))"
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        previous_pattern = _keyword_pattern(previous_keyword)
        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}{determiner}{keyword_pattern}",
            text,
        ):
            return True

        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{NEGATED_OBJECT_GAP_PATTERN}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}"
            rf"{determiner}{keyword_pattern}",
            text,
        ):
            return True

    list_tail_patterns = (
        rf"(?:\s*,\s*{action_keyword_pattern})*"
        rf"\s*,?\s+(?:or|nor|and)\s+{action_keyword_pattern}",
        rf"(?:\s*,\s*{action_keyword_pattern}){{2,}}",
    )
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        for list_tail_pattern in list_tail_patterns:
            for match in re.finditer(
                rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
                rf"{determiner}{_keyword_pattern(previous_keyword)}"
                rf"(?P<tail>{list_tail_pattern})",
                text,
            ):
                if re.search(keyword_pattern, match.group("tail")):
                    return True

    return False


def _has_by_a_long_shot_inversion_before_keyword(text: str, keyword: str) -> bool:
    """True for "Not/Never by a long shot would I <action>".

    Emphasis owns "Don't by a long shot cancel" and "I would not by a long
    shot cancel". Inversion puts an auxiliary and subject between the idiom
    and the action. A comma after the idiom is an aside. "can" and "could"
    are not auxiliaries here. Clause-final "cancel by a long shot" is not
    this scan.
    """
    if "by a long shot" not in text:
        return False

    if (
        re.search(
            r"(?<!\w)(?:not|never)(?!\w)(?:\s*,\s*)?\s*"
            r"by\s+a\s+long\s+shot(?!\w)"
            r"(?!\s*,)\s+(?:should|would|will|shall|must|do|does|did|am|is|are|"
            r"was|were)(?!\w)",
            text,
        )
        is None
    ):
        return False

    keyword_pattern = _keyword_pattern(keyword)
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    prefix = BY_A_LONG_SHOT_INVERSION_PREFIX_PATTERN
    if re.search(
        rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+{determiner}{keyword_pattern}",
        text,
    ):
        return True

    if re.search(
        rf"(?<!\w){prefix}"
        rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
        rf"{DIRECT_OBJECT_NEGATION_VERB_PATTERN}\s+"
        rf"{DIRECT_OBJECT_PRE_NOUN_PATTERN}"
        rf"{keyword_pattern}",
        text,
    ):
        return True

    action_keyword_pattern = rf"(?:{determiner}(?:{_action_keyword_alternation()}))"
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        previous_pattern = _keyword_pattern(previous_keyword)
        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}{determiner}{keyword_pattern}",
            text,
        ):
            return True

        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{NEGATED_OBJECT_GAP_PATTERN}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}"
            rf"{determiner}{keyword_pattern}",
            text,
        ):
            return True

    list_tail_patterns = (
        rf"(?:\s*,\s*{action_keyword_pattern})*"
        rf"\s*,?\s+(?:or|nor|and)\s+{action_keyword_pattern}",
        rf"(?:\s*,\s*{action_keyword_pattern}){{2,}}",
    )
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        for list_tail_pattern in list_tail_patterns:
            for match in re.finditer(
                rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
                rf"{determiner}{_keyword_pattern(previous_keyword)}"
                rf"(?P<tail>{list_tail_pattern})",
                text,
            ):
                if re.search(keyword_pattern, match.group("tail")):
                    return True

    return False


def _has_in_your_wildest_dreams_inversion_before_keyword(
    text: str, keyword: str
) -> bool:
    """True for "Not/Never in your/my wildest dreams would I <action>".

    Emphasis owns "Don't in your wildest dreams cancel" and "I would not in
    my wildest dreams cancel". Inversion puts an auxiliary and subject
    between the idiom and the action. A comma after the idiom is an aside.
    "can" and "could" are not auxiliaries here. Clause-final "cancel in your
    wildest dreams" is not this scan.
    """
    if "in your wildest dreams" not in text and "in my wildest dreams" not in text:
        return False

    if (
        re.search(
            r"(?<!\w)(?:not|never)(?!\w)(?:\s*,\s*)?\s*"
            r"in\s+(?:your|my)\s+wildest\s+dreams(?!\w)"
            r"(?!\s*,)\s+(?:should|would|will|shall|must|do|does|did|am|is|are|"
            r"was|were)(?!\w)",
            text,
        )
        is None
    ):
        return False

    keyword_pattern = _keyword_pattern(keyword)
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    prefix = IN_YOUR_WILDEST_DREAMS_INVERSION_PREFIX_PATTERN
    if re.search(
        rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+{determiner}{keyword_pattern}",
        text,
    ):
        return True

    if re.search(
        rf"(?<!\w){prefix}"
        rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
        rf"{DIRECT_OBJECT_NEGATION_VERB_PATTERN}\s+"
        rf"{DIRECT_OBJECT_PRE_NOUN_PATTERN}"
        rf"{keyword_pattern}",
        text,
    ):
        return True

    action_keyword_pattern = rf"(?:{determiner}(?:{_action_keyword_alternation()}))"
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        previous_pattern = _keyword_pattern(previous_keyword)
        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}{determiner}{keyword_pattern}",
            text,
        ):
            return True

        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{NEGATED_OBJECT_GAP_PATTERN}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}"
            rf"{determiner}{keyword_pattern}",
            text,
        ):
            return True

    list_tail_patterns = (
        rf"(?:\s*,\s*{action_keyword_pattern})*"
        rf"\s*,?\s+(?:or|nor|and)\s+{action_keyword_pattern}",
        rf"(?:\s*,\s*{action_keyword_pattern}){{2,}}",
    )
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        for list_tail_pattern in list_tail_patterns:
            for match in re.finditer(
                rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
                rf"{determiner}{_keyword_pattern(previous_keyword)}"
                rf"(?P<tail>{list_tail_pattern})",
                text,
            ):
                if re.search(keyword_pattern, match.group("tail")):
                    return True

    return False


def _has_not_a_chance_inversion_before_keyword(text: str, keyword: str) -> bool:
    """True for "Not a chance would/will I <action>".

    The idiom is the refusal. A comma after it is an aside. "can" and
    "could" are not auxiliaries here. Clause-final "cancel, not a chance"
    is not this scan. Bare "chance" is not a fast reject.
    """
    if "not a chance" not in text:
        return False

    if (
        re.search(
            r"(?<!\w)not(?!\w)\s+a\s+chance(?!\w)"
            r"(?!\s*,)\s+(?:should|would|will|shall|must|do|does|did|am|is|are|"
            r"was|were)(?!\w)",
            text,
        )
        is None
    ):
        return False

    keyword_pattern = _keyword_pattern(keyword)
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    prefix = NOT_A_CHANCE_INVERSION_PREFIX_PATTERN
    if re.search(
        rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+{determiner}{keyword_pattern}",
        text,
    ):
        return True

    if re.search(
        rf"(?<!\w){prefix}"
        rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
        rf"{DIRECT_OBJECT_NEGATION_VERB_PATTERN}\s+"
        rf"{DIRECT_OBJECT_PRE_NOUN_PATTERN}"
        rf"{keyword_pattern}",
        text,
    ):
        return True

    action_keyword_pattern = rf"(?:{determiner}(?:{_action_keyword_alternation()}))"
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        previous_pattern = _keyword_pattern(previous_keyword)
        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}{determiner}{keyword_pattern}",
            text,
        ):
            return True

        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{NEGATED_OBJECT_GAP_PATTERN}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}"
            rf"{determiner}{keyword_pattern}",
            text,
        ):
            return True

    list_tail_patterns = (
        rf"(?:\s*,\s*{action_keyword_pattern})*"
        rf"\s*,?\s+(?:or|nor|and)\s+{action_keyword_pattern}",
        rf"(?:\s*,\s*{action_keyword_pattern}){{2,}}",
    )
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        for list_tail_pattern in list_tail_patterns:
            for match in re.finditer(
                rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
                rf"{determiner}{_keyword_pattern(previous_keyword)}"
                rf"(?P<tail>{list_tail_pattern})",
                text,
            ):
                if re.search(keyword_pattern, match.group("tail")):
                    return True

    return False


def _has_like_hell_inversion_before_keyword(text: str, keyword: str) -> bool:
    """True for "Like hell would/will I <action>".

    The idiom is the refusal. A comma after it is an aside. "can" and
    "could" are not auxiliaries here. Clause-final "cancel like hell" is
    not this scan. Bare "hell" is not a fast reject.
    """
    if "like hell" not in text:
        return False

    if (
        re.search(
            r"(?<!\w)like(?!\w)\s+hell(?!\w)"
            r"(?!\s*,)\s+(?:should|would|will|shall|must|do|does|did|am|is|are|"
            r"was|were)(?!\w)",
            text,
        )
        is None
    ):
        return False

    keyword_pattern = _keyword_pattern(keyword)
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    prefix = LIKE_HELL_INVERSION_PREFIX_PATTERN
    if re.search(
        rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+{determiner}{keyword_pattern}",
        text,
    ):
        return True

    if re.search(
        rf"(?<!\w){prefix}"
        rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
        rf"{DIRECT_OBJECT_NEGATION_VERB_PATTERN}\s+"
        rf"{DIRECT_OBJECT_PRE_NOUN_PATTERN}"
        rf"{keyword_pattern}",
        text,
    ):
        return True

    action_keyword_pattern = rf"(?:{determiner}(?:{_action_keyword_alternation()}))"
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        previous_pattern = _keyword_pattern(previous_keyword)
        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}{determiner}{keyword_pattern}",
            text,
        ):
            return True

        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{NEGATED_OBJECT_GAP_PATTERN}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}"
            rf"{determiner}{keyword_pattern}",
            text,
        ):
            return True

    list_tail_patterns = (
        rf"(?:\s*,\s*{action_keyword_pattern})*"
        rf"\s*,?\s+(?:or|nor|and)\s+{action_keyword_pattern}",
        rf"(?:\s*,\s*{action_keyword_pattern}){{2,}}",
    )
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        for list_tail_pattern in list_tail_patterns:
            for match in re.finditer(
                rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
                rf"{determiner}{_keyword_pattern(previous_keyword)}"
                rf"(?P<tail>{list_tail_pattern})",
                text,
            ):
                if re.search(keyword_pattern, match.group("tail")):
                    return True

    return False


def _has_no_way_in_hell_inversion_before_keyword(text: str, keyword: str) -> bool:
    """True for "No way in hell would/will I <action>".

    The idiom is the refusal. A comma after it is an aside. "can" and
    "could" are not auxiliaries here. Clause-final "cancel, no way in hell"
    is not this scan. Bare "hell" is not a fast reject.
    """
    if "no way in hell" not in text:
        return False

    if (
        re.search(
            r"(?<!\w)no(?!\w)\s+way(?!\w)\s+in(?!\w)\s+hell(?!\w)"
            r"(?!\s*,)\s+(?:should|would|will|shall|must|do|does|did|am|is|are|"
            r"was|were)(?!\w)",
            text,
        )
        is None
    ):
        return False

    keyword_pattern = _keyword_pattern(keyword)
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    prefix = NO_WAY_IN_HELL_INVERSION_PREFIX_PATTERN
    if re.search(
        rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+{determiner}{keyword_pattern}",
        text,
    ):
        return True

    if re.search(
        rf"(?<!\w){prefix}"
        rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
        rf"{DIRECT_OBJECT_NEGATION_VERB_PATTERN}\s+"
        rf"{DIRECT_OBJECT_PRE_NOUN_PATTERN}"
        rf"{keyword_pattern}",
        text,
    ):
        return True

    action_keyword_pattern = rf"(?:{determiner}(?:{_action_keyword_alternation()}))"
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        previous_pattern = _keyword_pattern(previous_keyword)
        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}{determiner}{keyword_pattern}",
            text,
        ):
            return True

        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{NEGATED_OBJECT_GAP_PATTERN}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}"
            rf"{determiner}{keyword_pattern}",
            text,
        ):
            return True

    list_tail_patterns = (
        rf"(?:\s*,\s*{action_keyword_pattern})*"
        rf"\s*,?\s+(?:or|nor|and)\s+{action_keyword_pattern}",
        rf"(?:\s*,\s*{action_keyword_pattern}){{2,}}",
    )
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        for list_tail_pattern in list_tail_patterns:
            for match in re.finditer(
                rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
                rf"{determiner}{_keyword_pattern(previous_keyword)}"
                rf"(?P<tail>{list_tail_pattern})",
                text,
            ):
                if re.search(keyword_pattern, match.group("tail")):
                    return True

    return False


def _has_no_way_on_earth_inversion_before_keyword(text: str, keyword: str) -> bool:
    """True for "No way on earth would/will I <action>".

    The idiom is the refusal. A comma after it is an aside. "can" and
    "could" are not auxiliaries here. Clause-final "cancel, no way on earth"
    is not this scan. Bare "earth" is not a fast reject. "No way on this
    earth", "No way in hell", and bare "no way" are different scans.
    """
    if "no way on earth" not in text:
        return False

    if (
        re.search(
            r"(?<!\w)no(?!\w)\s+way(?!\w)\s+on(?!\w)\s+earth(?!\w)"
            r"(?!\s*,)\s+(?:should|would|will|shall|must|do|does|did|am|is|are|"
            r"was|were)(?!\w)",
            text,
        )
        is None
    ):
        return False

    keyword_pattern = _keyword_pattern(keyword)
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    prefix = NO_WAY_ON_EARTH_INVERSION_PREFIX_PATTERN
    if re.search(
        rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+{determiner}{keyword_pattern}",
        text,
    ):
        return True

    if re.search(
        rf"(?<!\w){prefix}"
        rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
        rf"{DIRECT_OBJECT_NEGATION_VERB_PATTERN}\s+"
        rf"{DIRECT_OBJECT_PRE_NOUN_PATTERN}"
        rf"{keyword_pattern}",
        text,
    ):
        return True

    action_keyword_pattern = rf"(?:{determiner}(?:{_action_keyword_alternation()}))"
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        previous_pattern = _keyword_pattern(previous_keyword)
        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}{determiner}{keyword_pattern}",
            text,
        ):
            return True

        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{NEGATED_OBJECT_GAP_PATTERN}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}"
            rf"{determiner}{keyword_pattern}",
            text,
        ):
            return True

    list_tail_patterns = (
        rf"(?:\s*,\s*{action_keyword_pattern})*"
        rf"\s*,?\s+(?:or|nor|and)\s+{action_keyword_pattern}",
        rf"(?:\s*,\s*{action_keyword_pattern}){{2,}}",
    )
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        for list_tail_pattern in list_tail_patterns:
            for match in re.finditer(
                rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
                rf"{determiner}{_keyword_pattern(previous_keyword)}"
                rf"(?P<tail>{list_tail_pattern})",
                text,
            ):
                if re.search(keyword_pattern, match.group("tail")):
                    return True

    return False


def _has_no_way_on_this_earth_inversion_before_keyword(text: str, keyword: str) -> bool:
    """True for "No way on this earth would/will I <action>".

    The idiom is the refusal. A comma after it is an aside. "can" and
    "could" are not auxiliaries here. Clause-final "cancel, no way on this
    earth" is not this scan. Bare "earth" is not a fast reject. "No way on
    earth", "no way on the earth", "no way in hell", and bare "no way" are
    different scans.
    """
    if "no way on this earth" not in text:
        return False

    if (
        re.search(
            r"(?<!\w)no(?!\w)\s+way(?!\w)\s+on(?!\w)\s+this(?!\w)\s+earth(?!\w)"
            r"(?!\s*,)\s+(?:should|would|will|shall|must|do|does|did|am|is|are|"
            r"was|were)(?!\w)",
            text,
        )
        is None
    ):
        return False

    keyword_pattern = _keyword_pattern(keyword)
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    prefix = NO_WAY_ON_THIS_EARTH_INVERSION_PREFIX_PATTERN
    if re.search(
        rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+{determiner}{keyword_pattern}",
        text,
    ):
        return True

    if re.search(
        rf"(?<!\w){prefix}"
        rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
        rf"{DIRECT_OBJECT_NEGATION_VERB_PATTERN}\s+"
        rf"{DIRECT_OBJECT_PRE_NOUN_PATTERN}"
        rf"{keyword_pattern}",
        text,
    ):
        return True

    action_keyword_pattern = rf"(?:{determiner}(?:{_action_keyword_alternation()}))"
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        previous_pattern = _keyword_pattern(previous_keyword)
        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}{determiner}{keyword_pattern}",
            text,
        ):
            return True

        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{NEGATED_OBJECT_GAP_PATTERN}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}"
            rf"{determiner}{keyword_pattern}",
            text,
        ):
            return True

    list_tail_patterns = (
        rf"(?:\s*,\s*{action_keyword_pattern})*"
        rf"\s*,?\s+(?:or|nor|and)\s+{action_keyword_pattern}",
        rf"(?:\s*,\s*{action_keyword_pattern}){{2,}}",
    )
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        for list_tail_pattern in list_tail_patterns:
            for match in re.finditer(
                rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
                rf"{determiner}{_keyword_pattern(previous_keyword)}"
                rf"(?P<tail>{list_tail_pattern})",
                text,
            ):
                if re.search(keyword_pattern, match.group("tail")):
                    return True

    return False


def _has_no_way_on_the_earth_inversion_before_keyword(text: str, keyword: str) -> bool:
    """True for "No way on the earth would/will I <action>".

    The idiom is the refusal. A comma after it is an aside. "can" and
    "could" are not auxiliaries here. Clause-final "cancel, no way on the
    earth" is not this scan. Bare "earth" is not a fast reject. "No way on
    earth", "no way on this earth", "no way on God's earth", "no way in hell",
    and bare "no way" are different scans.
    """
    if "no way on the earth" not in text:
        return False

    if (
        re.search(
            r"(?<!\w)no(?!\w)\s+way(?!\w)\s+on(?!\w)\s+the(?!\w)\s+earth(?!\w)"
            r"(?!\s*,)\s+(?:should|would|will|shall|must|do|does|did|am|is|are|"
            r"was|were)(?!\w)",
            text,
        )
        is None
    ):
        return False

    keyword_pattern = _keyword_pattern(keyword)
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    prefix = NO_WAY_ON_THE_EARTH_INVERSION_PREFIX_PATTERN
    if re.search(
        rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+{determiner}{keyword_pattern}",
        text,
    ):
        return True

    if re.search(
        rf"(?<!\w){prefix}"
        rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
        rf"{DIRECT_OBJECT_NEGATION_VERB_PATTERN}\s+"
        rf"{DIRECT_OBJECT_PRE_NOUN_PATTERN}"
        rf"{keyword_pattern}",
        text,
    ):
        return True

    action_keyword_pattern = rf"(?:{determiner}(?:{_action_keyword_alternation()}))"
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        previous_pattern = _keyword_pattern(previous_keyword)
        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}{determiner}{keyword_pattern}",
            text,
        ):
            return True

        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{NEGATED_OBJECT_GAP_PATTERN}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}"
            rf"{determiner}{keyword_pattern}",
            text,
        ):
            return True

    list_tail_patterns = (
        rf"(?:\s*,\s*{action_keyword_pattern})*"
        rf"\s*,?\s+(?:or|nor|and)\s+{action_keyword_pattern}",
        rf"(?:\s*,\s*{action_keyword_pattern}){{2,}}",
    )
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        for list_tail_pattern in list_tail_patterns:
            for match in re.finditer(
                rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
                rf"{determiner}{_keyword_pattern(previous_keyword)}"
                rf"(?P<tail>{list_tail_pattern})",
                text,
            ):
                if re.search(keyword_pattern, match.group("tail")):
                    return True

    return False


def _has_no_way_on_gods_earth_inversion_before_keyword(text: str, keyword: str) -> bool:
    """True for "No way on God's earth would/will I <action>".

    The idiom is the refusal. A comma after it is an aside. "can" and
    "could" are not auxiliaries here. Clause-final "cancel, no way on God's
    earth" is not this scan. Bare "earth" is not a fast reject. "No way on
    earth", "no way on the earth", "no way on this earth", "no way in hell",
    and bare "no way" are different scans. "God's green earth" stays on
    the green-earth scan ("green" is not absent).
    """
    if "no way on god's earth" not in text:
        return False

    if (
        re.search(
            r"(?<!\w)no(?!\w)\s+way(?!\w)\s+on(?!\w)\s+god's(?!\w)\s+earth(?!\w)"
            r"(?!\s*,)\s+(?:should|would|will|shall|must|do|does|did|am|is|are|"
            r"was|were)(?!\w)",
            text,
        )
        is None
    ):
        return False

    keyword_pattern = _keyword_pattern(keyword)
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    prefix = NO_WAY_ON_GODS_EARTH_INVERSION_PREFIX_PATTERN
    if re.search(
        rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+{determiner}{keyword_pattern}",
        text,
    ):
        return True

    if re.search(
        rf"(?<!\w){prefix}"
        rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
        rf"{DIRECT_OBJECT_NEGATION_VERB_PATTERN}\s+"
        rf"{DIRECT_OBJECT_PRE_NOUN_PATTERN}"
        rf"{keyword_pattern}",
        text,
    ):
        return True

    action_keyword_pattern = rf"(?:{determiner}(?:{_action_keyword_alternation()}))"
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        previous_pattern = _keyword_pattern(previous_keyword)
        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}{determiner}{keyword_pattern}",
            text,
        ):
            return True

        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{NEGATED_OBJECT_GAP_PATTERN}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}"
            rf"{determiner}{keyword_pattern}",
            text,
        ):
            return True

    list_tail_patterns = (
        rf"(?:\s*,\s*{action_keyword_pattern})*"
        rf"\s*,?\s+(?:or|nor|and)\s+{action_keyword_pattern}",
        rf"(?:\s*,\s*{action_keyword_pattern}){{2,}}",
    )
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        for list_tail_pattern in list_tail_patterns:
            for match in re.finditer(
                rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
                rf"{determiner}{_keyword_pattern(previous_keyword)}"
                rf"(?P<tail>{list_tail_pattern})",
                text,
            ):
                if re.search(keyword_pattern, match.group("tail")):
                    return True

    return False


def _has_no_way_on_gods_green_earth_inversion_before_keyword(
    text: str, keyword: str
) -> bool:
    """True for "No way on God's green earth would/will I <action>".

    The idiom is the refusal. A comma after it is an aside. "can" and
    "could" are not auxiliaries here. Clause-final "cancel, no way on God's
    green earth" is not this scan. Bare "earth", bare "green", and bare "god"
    are not a fast reject. "No way on God's earth", "no way on earth", "no way
    on the earth", "no way on this earth", "no way in hell", and bare "no way"
    are different scans. "God's good green earth" stays on the good-green-earth
    scan ("good" is not absent).
    """
    if "no way on god's green earth" not in text:
        return False

    if (
        re.search(
            r"(?<!\w)no(?!\w)\s+way(?!\w)\s+on(?!\w)\s+god's(?!\w)\s+green(?!\w)"
            r"\s+earth(?!\w)"
            r"(?!\s*,)\s+(?:should|would|will|shall|must|do|does|did|am|is|are|"
            r"was|were)(?!\w)",
            text,
        )
        is None
    ):
        return False

    keyword_pattern = _keyword_pattern(keyword)
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    prefix = NO_WAY_ON_GODS_GREEN_EARTH_INVERSION_PREFIX_PATTERN
    if re.search(
        rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+{determiner}{keyword_pattern}",
        text,
    ):
        return True

    if re.search(
        rf"(?<!\w){prefix}"
        rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
        rf"{DIRECT_OBJECT_NEGATION_VERB_PATTERN}\s+"
        rf"{DIRECT_OBJECT_PRE_NOUN_PATTERN}"
        rf"{keyword_pattern}",
        text,
    ):
        return True

    action_keyword_pattern = rf"(?:{determiner}(?:{_action_keyword_alternation()}))"
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        previous_pattern = _keyword_pattern(previous_keyword)
        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}{determiner}{keyword_pattern}",
            text,
        ):
            return True

        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{NEGATED_OBJECT_GAP_PATTERN}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}"
            rf"{determiner}{keyword_pattern}",
            text,
        ):
            return True

    list_tail_patterns = (
        rf"(?:\s*,\s*{action_keyword_pattern})*"
        rf"\s*,?\s+(?:or|nor|and)\s+{action_keyword_pattern}",
        rf"(?:\s*,\s*{action_keyword_pattern}){{2,}}",
    )
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        for list_tail_pattern in list_tail_patterns:
            for match in re.finditer(
                rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
                rf"{determiner}{_keyword_pattern(previous_keyword)}"
                rf"(?P<tail>{list_tail_pattern})",
                text,
            ):
                if re.search(keyword_pattern, match.group("tail")):
                    return True

    return False


def _has_no_way_on_gods_good_green_earth_inversion_before_keyword(
    text: str, keyword: str
) -> bool:
    """True for "No way on God's good green earth would/will I <action>".

    The idiom is the refusal. A comma after it is an aside. "can" and
    "could" are not auxiliaries here. Clause-final "cancel, no way on God's
    good green earth" is not this scan. Bare "earth", bare "green", bare
    "good", and bare "god" are not a fast reject. "No way on God's green
    earth", "no way on God's earth", "no way on earth", "no way on the earth",
    "no way on this earth", "no way in hell", and bare "no way" are different
    scans. "God's very good green earth" is not this scan.
    """
    if "no way on god's good green earth" not in text:
        return False

    if (
        re.search(
            r"(?<!\w)no(?!\w)\s+way(?!\w)\s+on(?!\w)\s+god's(?!\w)\s+good(?!\w)"
            r"\s+green(?!\w)\s+earth(?!\w)"
            r"(?!\s*,)\s+(?:should|would|will|shall|must|do|does|did|am|is|are|"
            r"was|were)(?!\w)",
            text,
        )
        is None
    ):
        return False

    keyword_pattern = _keyword_pattern(keyword)
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    prefix = NO_WAY_ON_GODS_GOOD_GREEN_EARTH_INVERSION_PREFIX_PATTERN
    if re.search(
        rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+{determiner}{keyword_pattern}",
        text,
    ):
        return True

    if re.search(
        rf"(?<!\w){prefix}"
        rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
        rf"{DIRECT_OBJECT_NEGATION_VERB_PATTERN}\s+"
        rf"{DIRECT_OBJECT_PRE_NOUN_PATTERN}"
        rf"{keyword_pattern}",
        text,
    ):
        return True

    action_keyword_pattern = rf"(?:{determiner}(?:{_action_keyword_alternation()}))"
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        previous_pattern = _keyword_pattern(previous_keyword)
        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}{determiner}{keyword_pattern}",
            text,
        ):
            return True

        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{NEGATED_OBJECT_GAP_PATTERN}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}"
            rf"{determiner}{keyword_pattern}",
            text,
        ):
            return True

    list_tail_patterns = (
        rf"(?:\s*,\s*{action_keyword_pattern})*"
        rf"\s*,?\s+(?:or|nor|and)\s+{action_keyword_pattern}",
        rf"(?:\s*,\s*{action_keyword_pattern}){{2,}}",
    )
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        for list_tail_pattern in list_tail_patterns:
            for match in re.finditer(
                rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
                rf"{determiner}{_keyword_pattern(previous_keyword)}"
                rf"(?P<tail>{list_tail_pattern})",
                text,
            ):
                if re.search(keyword_pattern, match.group("tail")):
                    return True

    return False


def _has_no_way_in_the_world_inversion_before_keyword(text: str, keyword: str) -> bool:
    """True for "No way in the world would/will I <action>".

    The idiom is the refusal. A comma after it is an aside. "can" and
    "could" are not auxiliaries here. Clause-final "cancel, no way in the
    world" is not this scan. Bare "world" is not a fast reject. "No way in
    hell", "no way on earth", "no way in this world", and bare "no way" are
    different scans.
    """
    if "no way in the world" not in text:
        return False

    if (
        re.search(
            r"(?<!\w)no(?!\w)\s+way(?!\w)\s+in(?!\w)\s+the(?!\w)\s+world(?!\w)"
            r"(?!\s*,)\s+(?:should|would|will|shall|must|do|does|did|am|is|are|"
            r"was|were)(?!\w)",
            text,
        )
        is None
    ):
        return False

    keyword_pattern = _keyword_pattern(keyword)
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    prefix = NO_WAY_IN_THE_WORLD_INVERSION_PREFIX_PATTERN
    if re.search(
        rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+{determiner}{keyword_pattern}",
        text,
    ):
        return True

    if re.search(
        rf"(?<!\w){prefix}"
        rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
        rf"{DIRECT_OBJECT_NEGATION_VERB_PATTERN}\s+"
        rf"{DIRECT_OBJECT_PRE_NOUN_PATTERN}"
        rf"{keyword_pattern}",
        text,
    ):
        return True

    action_keyword_pattern = rf"(?:{determiner}(?:{_action_keyword_alternation()}))"
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        previous_pattern = _keyword_pattern(previous_keyword)
        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}{determiner}{keyword_pattern}",
            text,
        ):
            return True

        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{NEGATED_OBJECT_GAP_PATTERN}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}"
            rf"{determiner}{keyword_pattern}",
            text,
        ):
            return True

    list_tail_patterns = (
        rf"(?:\s*,\s*{action_keyword_pattern})*"
        rf"\s*,?\s+(?:or|nor|and)\s+{action_keyword_pattern}",
        rf"(?:\s*,\s*{action_keyword_pattern}){{2,}}",
    )
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        for list_tail_pattern in list_tail_patterns:
            for match in re.finditer(
                rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
                rf"{determiner}{_keyword_pattern(previous_keyword)}"
                rf"(?P<tail>{list_tail_pattern})",
                text,
            ):
                if re.search(keyword_pattern, match.group("tail")):
                    return True

    return False


def _has_no_way_in_this_world_inversion_before_keyword(text: str, keyword: str) -> bool:
    """True for "No way in this world would/will I <action>".

    The idiom is the refusal. A comma after it is an aside. "can" and
    "could" are not auxiliaries here. Clause-final "cancel, no way in this
    world" is not this scan. Bare "world" is not a fast reject. "No way in
    the world", "no way in hell", "no way on earth", and bare "no way" are
    different scans.
    """
    if "no way in this world" not in text:
        return False

    if (
        re.search(
            r"(?<!\w)no(?!\w)\s+way(?!\w)\s+in(?!\w)\s+this(?!\w)\s+world(?!\w)"
            r"(?!\s*,)\s+(?:should|would|will|shall|must|do|does|did|am|is|are|"
            r"was|were)(?!\w)",
            text,
        )
        is None
    ):
        return False

    keyword_pattern = _keyword_pattern(keyword)
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    prefix = NO_WAY_IN_THIS_WORLD_INVERSION_PREFIX_PATTERN
    if re.search(
        rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+{determiner}{keyword_pattern}",
        text,
    ):
        return True

    if re.search(
        rf"(?<!\w){prefix}"
        rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
        rf"{DIRECT_OBJECT_NEGATION_VERB_PATTERN}\s+"
        rf"{DIRECT_OBJECT_PRE_NOUN_PATTERN}"
        rf"{keyword_pattern}",
        text,
    ):
        return True

    action_keyword_pattern = rf"(?:{determiner}(?:{_action_keyword_alternation()}))"
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        previous_pattern = _keyword_pattern(previous_keyword)
        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}{determiner}{keyword_pattern}",
            text,
        ):
            return True

        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{NEGATED_OBJECT_GAP_PATTERN}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}"
            rf"{determiner}{keyword_pattern}",
            text,
        ):
            return True

    list_tail_patterns = (
        rf"(?:\s*,\s*{action_keyword_pattern})*"
        rf"\s*,?\s+(?:or|nor|and)\s+{action_keyword_pattern}",
        rf"(?:\s*,\s*{action_keyword_pattern}){{2,}}",
    )
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        for list_tail_pattern in list_tail_patterns:
            for match in re.finditer(
                rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
                rf"{determiner}{_keyword_pattern(previous_keyword)}"
                rf"(?P<tail>{list_tail_pattern})",
                text,
            ):
                if re.search(keyword_pattern, match.group("tail")):
                    return True

    return False


def _has_no_way_inversion_before_keyword(text: str, keyword: str) -> bool:
    """True for "No way would/will I <action>".

    The idiom is the refusal. A comma after it is an aside. "can" and
    "could" are not auxiliaries here. Clause-final "cancel, no way" is not
    this scan. Bare "way" and bare "no" are not a fast reject. "No way in
    hell", "no way on this earth", "no way in the world", and "no way in this
    world" are different scans: "in" and "on" are not auxiliaries.
    """
    if "no way" not in text:
        return False

    if (
        re.search(
            r"(?<!\w)no(?!\w)\s+way(?!\w)"
            r"(?!\s*,)\s+(?:should|would|will|shall|must|do|does|did|am|is|are|"
            r"was|were)(?!\w)",
            text,
        )
        is None
    ):
        return False

    keyword_pattern = _keyword_pattern(keyword)
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    prefix = NO_WAY_INVERSION_PREFIX_PATTERN
    if re.search(
        rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+{determiner}{keyword_pattern}",
        text,
    ):
        return True

    if re.search(
        rf"(?<!\w){prefix}"
        rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
        rf"{DIRECT_OBJECT_NEGATION_VERB_PATTERN}\s+"
        rf"{DIRECT_OBJECT_PRE_NOUN_PATTERN}"
        rf"{keyword_pattern}",
        text,
    ):
        return True

    action_keyword_pattern = rf"(?:{determiner}(?:{_action_keyword_alternation()}))"
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        previous_pattern = _keyword_pattern(previous_keyword)
        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}{determiner}{keyword_pattern}",
            text,
        ):
            return True

        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{NEGATED_OBJECT_GAP_PATTERN}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}"
            rf"{determiner}{keyword_pattern}",
            text,
        ):
            return True

    list_tail_patterns = (
        rf"(?:\s*,\s*{action_keyword_pattern})*"
        rf"\s*,?\s+(?:or|nor|and)\s+{action_keyword_pattern}",
        rf"(?:\s*,\s*{action_keyword_pattern}){{2,}}",
    )
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        for list_tail_pattern in list_tail_patterns:
            for match in re.finditer(
                rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
                rf"{determiner}{_keyword_pattern(previous_keyword)}"
                rf"(?P<tail>{list_tail_pattern})",
                text,
            ):
                if re.search(keyword_pattern, match.group("tail")):
                    return True

    return False


def _has_negative_auxiliary_inversion_before_keyword(text: str, keyword: str) -> bool:
    """True for "Never/Nor/Neither would/will I <action>" and "I never will".

    The auxiliary sits between the negative and the action, which the shared
    negation gap does not cross. A comma before the auxiliary is an aside.
    "can"/"could" are not auxiliaries here. "too late" after the auxiliary
    is not this scan.     "It's never too late to cancel" is not this scan.
    """
    if "never" not in text and "nor" not in text and "neither" not in text:
        return False

    if (
        re.search(
            r"(?<!\w)(?:never|nor|neither)(?!\w)"
            r"(?:\s+(?:again|ever)\b){0,2}"
            r"(?!\s*,)"
            r"\s+(?:should|would|will|shall|must|do|does|did|am|is|are|was|were)(?!\w)",
            text,
        )
        is None
    ):
        return False

    keyword_pattern = _keyword_pattern(keyword)
    determiner = rf"(?:{SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN}\s+)?"
    prefix = NEGATIVE_AUXILIARY_INVERSION_PREFIX_PATTERN
    if re.search(
        rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+{determiner}{keyword_pattern}",
        text,
    ):
        return True

    if re.search(
        rf"(?<!\w){prefix}"
        rf"(?:\s+{NEGATION_ADVERB_PATTERN}){{0,2}}\s+"
        rf"{DIRECT_OBJECT_NEGATION_VERB_PATTERN}\s+"
        rf"{DIRECT_OBJECT_PRE_NOUN_PATTERN}"
        rf"{keyword_pattern}",
        text,
    ):
        return True

    action_keyword_pattern = rf"(?:{determiner}(?:{_action_keyword_alternation()}))"
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        previous_pattern = _keyword_pattern(previous_keyword)
        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}{determiner}{keyword_pattern}",
            text,
        ):
            return True

        if re.search(
            rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{determiner}{previous_pattern}"
            rf"{NEGATED_OBJECT_GAP_PATTERN}"
            rf"{ACTION_CHOICE_CONJUNCTION_PATTERN}"
            rf"{determiner}{keyword_pattern}",
            text,
        ):
            return True

    list_tail_patterns = (
        rf"(?:\s*,\s*{action_keyword_pattern})*"
        rf"\s*,?\s+(?:or|nor|and)\s+{action_keyword_pattern}",
        rf"(?:\s*,\s*{action_keyword_pattern}){{2,}}",
    )
    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        for list_tail_pattern in list_tail_patterns:
            for match in re.finditer(
                rf"(?<!\w){prefix}{NEGATION_TARGET_GAP_PATTERN}\s+"
                rf"{determiner}{_keyword_pattern(previous_keyword)}"
                rf"(?P<tail>{list_tail_pattern})",
                text,
            ):
                if re.search(keyword_pattern, match.group("tail")):
                    return True

    return False


def _has_neither_nor_action_before_keyword(text: str, keyword: str) -> bool:
    """True when an action is a conjunct of "neither ... nor/or ...".

    "I will neither cancel nor reschedule" rules out both actions. The
    auxiliary-inversion scan does not match because the next word is the
    action. A comma right after "neither" is an aside. The first conjunct
    must be an action, so "Neither John nor I will cancel" stays out.
    """
    if "neither" not in text:
        return False

    if re.search(r"(?<!\w)neither(?!\w)(?!\s*,)", text) is None:
        return False

    if re.search(r"(?<!\w)(?:nor|or)(?!\w)", text) is None:
        return False

    keyword_pattern = _keyword_pattern(keyword)
    adverb = NEGATION_ADVERB_PATTERN
    determiner = SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN
    conjunct = (
        rf"(?:(?:{NEITHER_NOR_BRIDGE_PATTERN})\s+)?"
        rf"(?:(?:{NEITHER_NOR_NOUN_VERB_PATTERN})\s+)?"
        rf"(?:(?:{determiner})\s+)?"
        rf"(?:{_action_keyword_alternation()})"
        rf"(?:\s+{NEITHER_NOR_OBJECT_TOKEN_PATTERN}){{0,6}}"
    )
    generic = (
        rf"(?:to\s+)?"
        rf"(?:(?:{determiner})\s+)?"
        rf"{NEITHER_NOR_OBJECT_TOKEN_PATTERN}"
        rf"(?:\s+{NEITHER_NOR_OBJECT_TOKEN_PATTERN}){{0,5}}"
    )
    tail = rf"(?:{conjunct}|{generic})"
    span = (
        r"(?<!\w)neither(?!\w)(?!\s*,)"
        rf"(?:\s+{adverb}){{0,2}}\s+"
        rf"{conjunct}"
        rf"(?:\s*,\s+{conjunct})*"
        rf"(?:\s*,?\s+(?:nor|or)(?!\w)(?:\s+{adverb}){{0,2}}\s+{tail})+"
    )
    for match in re.finditer(span, text):
        if re.search(keyword_pattern, match.group(0)):
            return True

    return False


def _not_either_or_span_re() -> re.Pattern[str]:
    """Compiled once. The span is the same for every keyword."""
    global _NOT_EITHER_OR_SPAN_RE
    if _NOT_EITHER_OR_SPAN_RE is not None:
        return _NOT_EITHER_OR_SPAN_RE

    adverb = NEGATION_ADVERB_PATTERN
    determiner = SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN
    conjunct = (
        rf"(?:(?:{NEITHER_NOR_BRIDGE_PATTERN})\s+)?"
        rf"(?:(?:{NEITHER_NOR_NOUN_VERB_PATTERN})\s+)?"
        rf"(?:(?:{determiner})\s+)?"
        rf"(?:{_action_keyword_alternation()})"
        rf"(?:\s+{NEITHER_NOR_OBJECT_TOKEN_PATTERN}){{0,6}}"
    )
    generic = (
        rf"(?:to\s+)?"
        rf"(?:(?:{determiner})\s+)?"
        rf"{NEITHER_NOR_OBJECT_TOKEN_PATTERN}"
        rf"(?:\s+{NEITHER_NOR_OBJECT_TOKEN_PATTERN}){{0,5}}"
    )
    item = rf"(?:{conjunct}|{generic})"
    _NOT_EITHER_OR_SPAN_RE = re.compile(
        rf"(?<!\w){NEGATION_PREFIX_PATTERN}"
        rf"(?:\s+{adverb}){{0,2}}"
        rf"(?:\s+{NOT_EITHER_OR_BEFORE_BRIDGE_PATTERN})?"
        rf"(?:\s+{adverb}){{0,2}}"
        r"\s+either(?!\w)(?!\s*,)"
        rf"(?:\s+{adverb}){{0,2}}\s+"
        rf"{item}"
        rf"(?:\s*,\s+{item})*"
        rf"(?:\s*,?\s+(?:or|nor)(?!\w)(?:\s+{adverb}){{0,2}}\s+{item})+"
    )
    return _NOT_EITHER_OR_SPAN_RE


def _has_not_either_or_action_before_keyword(text: str, keyword: str) -> bool:
    """True when negation scopes over "either ... or/nor ...".

    "I'm not going to either cancel or book" rules out both actions. The
    shared gap does not cross "either", and the neither/nor scan does not
    match because the word is "either". A comma right after "either", or
    between the negation and "either", is an aside. "can't"/"cannot" are
    not this scan. "I'm not allowed to either cancel or book", "I'm not
    permitted to either cancel or reschedule", "I'm not required to
    either cancel or book", "I'm not compelled to either cancel or
    book", "I'm not ordered to either cancel or book", and "I'm not
    told to either cancel or book" are this scan. "go and either",
    "try to either", "being required", "being compelled", "being
    ordered", "being told", "requiring them to either", "compelling
    them to either", "ordering them to either", and "telling them to
    either" are not. Bare "Either cancel or reschedule" stays a choice.
    """
    if "either" not in text:
        return False

    # "neither" contains the letters "either". Only a standalone word counts.
    if re.search(r"(?<!\w)either(?!\w)", text) is None:
        return False

    if re.search(r"(?<!\w)either(?!\w)(?!\s*,)", text) is None:
        return False

    if re.search(r"(?<!\w)(?:or|nor)(?!\w)", text) is None:
        return False

    if re.search(
        r"(?<!\w)(?:not|never|no\s+longer|don't|dont|donot|doesn't|doesnt|"
        r"won't|wont|shouldn't|shouldnt|mustn't|mustnt|needn't|neednt|"
        r"shan't|shant|oughtn't|oughtnt|daren't|darent|mayn't|maynt|"
        r"mightn't|mightnt|wouldn't|wouldnt|couldn't|couldnt|didn't|didnt|"
        r"wasn't|wasnt|weren't|werent|haven't|havent|hadn't|hadnt|"
        r"hasn't|hasnt|isn't|isnt|aren't|arent|ain't|aint)(?!\w)",
        text,
    ) is None:
        return False

    keyword_pattern = _keyword_pattern(keyword)
    for match in _not_either_or_span_re().finditer(text):
        if re.search(keyword_pattern, match.group(0)):
            return True

    return False


def _speech_act_either_or_res() -> tuple[re.Pattern[str], re.Pattern[str]]:
    """Compiled once. Refuse/decline cannot take an object before "to"."""
    global _SPEECH_ACT_EITHER_OR_REFUSE_RE, _SPEECH_ACT_EITHER_OR_FORBID_RE
    if (
        _SPEECH_ACT_EITHER_OR_REFUSE_RE is not None
        and _SPEECH_ACT_EITHER_OR_FORBID_RE is not None
    ):
        return _SPEECH_ACT_EITHER_OR_REFUSE_RE, _SPEECH_ACT_EITHER_OR_FORBID_RE

    adverb = NEGATION_ADVERB_PATTERN
    determiner = SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN
    conjunct = (
        rf"(?:(?:{NEITHER_NOR_BRIDGE_PATTERN})\s+)?"
        rf"(?:(?:{NEITHER_NOR_NOUN_VERB_PATTERN})\s+)?"
        rf"(?:(?:{determiner})\s+)?"
        rf"(?:{_action_keyword_alternation()})"
        rf"(?:\s+{NEITHER_NOR_OBJECT_TOKEN_PATTERN}){{0,6}}"
    )
    generic = (
        rf"(?:to\s+)?"
        rf"(?:(?:{determiner})\s+)?"
        rf"{NEITHER_NOR_OBJECT_TOKEN_PATTERN}"
        rf"(?:\s+{NEITHER_NOR_OBJECT_TOKEN_PATTERN}){{0,5}}"
    )
    item = rf"(?:{conjunct}|{generic})"
    tail = (
        rf"(?:\s+{adverb}){{0,2}}\s+"
        rf"{item}"
        rf"(?:\s*,\s+{item})*"
        rf"(?:\s*,?\s+(?:or|nor)(?!\w)(?:\s+{adverb}){{0,2}}\s+{item})+"
    )
    # "refuse either to cancel" / "refuse either the cancellation" and
    # "refuse to either cancel". "either" stays attached to the verb; a
    # comma cannot sit between them.
    refuse_head = (
        rf"(?:"
        rf"\s+either(?!\w)(?!\s*,)(?:\s+to\b)?"
        rf"|"
        rf"(?:\s+{adverb}){{0,2}}\s+to\b"
        rf"(?:\s+{adverb}){{0,2}}\s+either(?!\w)(?!\s*,)"
        rf")"
    )
    obj = SPEECH_ACT_EITHER_OBJECT_TOKEN_PATTERN
    # Forbid may take an object ("forbid you to either", "forbidden from
    # either", "God forbid you either"). Refuse/decline may not.
    forbid_head = (
        rf"(?:"
        rf"(?:\s+{obj}){{0,6}}\s+either(?!\w)(?!\s*,)(?:\s+(?:to|from)\b)?"
        rf"|"
        rf"(?:\s+{obj}){{0,6}}(?:\s+{adverb}){{0,2}}\s+(?:to|from)\b"
        rf"(?:\s+{adverb}){{0,2}}\s+either(?!\w)(?!\s*,)"
        rf")"
    )
    _SPEECH_ACT_EITHER_OR_REFUSE_RE = re.compile(rf"^{refuse_head}{tail}")
    _SPEECH_ACT_EITHER_OR_FORBID_RE = re.compile(rf"^{forbid_head}{tail}")
    return _SPEECH_ACT_EITHER_OR_REFUSE_RE, _SPEECH_ACT_EITHER_OR_FORBID_RE


def _speech_act_verb_is_forbid(text: str, verb_end: int) -> bool:
    return (
        re.search(
            r"(?<!\w)(?:forbidding|forbids|forbade|forbidden|forbid)$",
            text[:verb_end],
        )
        is not None
    )


def _has_speech_act_either_or_action_before_keyword(text: str, keyword: str) -> bool:
    """True when a speech act scopes over "either ... or/nor ...".

    "I refuse to either cancel or book" rules out both actions. The
    speech-act gap does not cross "either", and the not-either-or scan does
    not match because "refuse" is not a negation prefix. A comma right after
    "either", or between the verb and "either", is an aside. A negated
    speech act ("Don't refuse to either cancel or book") stays executable.
    """
    if not _has_speech_act_refusal_marker(text):
        return False

    # "neither" contains the letters "either". Only a standalone word counts,
    # and a comma immediately after it is an aside.
    if re.search(r"(?<!\w)either(?!\w)(?!\s*,)", text) is None:
        return False

    if re.search(r"(?<!\w)(?:or|nor)(?!\w)", text) is None:
        return False

    refuse_re, forbid_re = _speech_act_either_or_res()
    keyword_pattern = _keyword_pattern(keyword)
    for end in _unnegated_speech_act_verb_ends(text):
        pattern = forbid_re if _speech_act_verb_is_forbid(text, end) else refuse_re
        match = pattern.match(text[end:])
        if match is not None and re.search(keyword_pattern, match.group(0)):
            return True

    return False


def _speech_act_serial_either_or_res() -> tuple[
    re.Pattern[str], re.Pattern[str], re.Pattern[str]
]:
    """Compiled once. Refuse/decline take "to"; forbid may take an object."""
    global _SPEECH_ACT_SERIAL_EITHER_OR_REFUSE_RE
    global _SPEECH_ACT_SERIAL_EITHER_OR_FORBID_RE
    global _SPEECH_ACT_SERIAL_EITHER_OR_GOD_FORBID_RE
    if (
        _SPEECH_ACT_SERIAL_EITHER_OR_REFUSE_RE is not None
        and _SPEECH_ACT_SERIAL_EITHER_OR_FORBID_RE is not None
        and _SPEECH_ACT_SERIAL_EITHER_OR_GOD_FORBID_RE is not None
    ):
        return (
            _SPEECH_ACT_SERIAL_EITHER_OR_REFUSE_RE,
            _SPEECH_ACT_SERIAL_EITHER_OR_FORBID_RE,
            _SPEECH_ACT_SERIAL_EITHER_OR_GOD_FORBID_RE,
        )

    adverb = NEGATION_ADVERB_PATTERN
    determiner = SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN
    conjunct = (
        rf"(?:(?:{NEITHER_NOR_BRIDGE_PATTERN})\s+)?"
        rf"(?:(?:{NEITHER_NOR_NOUN_VERB_PATTERN})\s+)?"
        rf"(?:(?:{determiner})\s+)?"
        rf"(?:{_action_keyword_alternation()})"
        rf"(?:\s+{NEITHER_NOR_OBJECT_TOKEN_PATTERN}){{0,6}}"
    )
    generic = (
        rf"(?:to\s+)?"
        rf"(?:(?:{determiner})\s+)?"
        rf"{NEITHER_NOR_OBJECT_TOKEN_PATTERN}"
        rf"(?:\s+{NEITHER_NOR_OBJECT_TOKEN_PATTERN}){{0,5}}"
    )
    item = rf"(?:{conjunct}|{generic})"
    tail = (
        rf"(?:\s+{adverb}){{0,2}}"
        rf"\s+{DARE_SERIAL_EITHER_OR_PATTERN}"
        rf"(?:\s+{adverb}){{0,2}}"
        rf"\s+either(?!\w)(?!\s*,)"
        rf"(?:\s+{adverb}){{0,2}}\s+"
        rf"{item}"
        rf"(?:\s*,\s+{item})*"
        rf"(?:\s*,?\s+(?:or|nor)(?!\w)(?:\s+{adverb}){{0,2}}\s+{item})+"
    )
    # "refuse to go and either" / "decline to try and either". No object
    # before "to", and no comma between "to" and the serial.
    refuse_head = rf"(?:\s+{adverb}){{0,2}}\s+to\b"
    obj = SPEECH_ACT_EITHER_OBJECT_TOKEN_PATTERN
    # "forbid you to go and either" / "forbidden from going ahead and either".
    forbid_head = (
        rf"(?:\s+{obj}){{0,6}}(?:\s+{adverb}){{0,2}}\s+(?:to|from)\b"
    )
    # "God forbid you go and either" has no "to". The same words after a
    # bare "forbid" ("I forbid you go and either") stay executable.
    god_head = (
        r"(?:\s+that(?!\w))?"
        r"(?:\s+(?:you|they|them|he|she|we|i|me|us|him|her|it|anyone|"
        r"someone|somebody|everybody|everyone)(?!\w))?"
        r"(?:\s+(?:should|would|will|shall|must)(?!\w))?"
        r"(?:\s*,)?"
    )
    _SPEECH_ACT_SERIAL_EITHER_OR_REFUSE_RE = re.compile(rf"^{refuse_head}{tail}")
    _SPEECH_ACT_SERIAL_EITHER_OR_FORBID_RE = re.compile(rf"^{forbid_head}{tail}")
    _SPEECH_ACT_SERIAL_EITHER_OR_GOD_FORBID_RE = re.compile(rf"^{god_head}{tail}")
    return (
        _SPEECH_ACT_SERIAL_EITHER_OR_REFUSE_RE,
        _SPEECH_ACT_SERIAL_EITHER_OR_FORBID_RE,
        _SPEECH_ACT_SERIAL_EITHER_OR_GOD_FORBID_RE,
    )


def _speech_act_verb_is_god_forbid(text: str, verb_end: int) -> bool:
    return (
        re.search(r"(?<!\w)(?:god|heaven)\s+forbids?$", text[:verb_end])
        is not None
    )


def _has_speech_act_serial_either_or_action_before_keyword(
    text: str, keyword: str
) -> bool:
    """True when a speech act scopes over a proceed-serial plus "either ... or/nor".

    "I refuse to go and either cancel or book" rules out both actions. The
    speech-act gap does not cross "either", and the speech-act either/or scan
    does not match because "go and" / "go ahead" / "try and" are not its
    bridge. A comma right after "either", or "please" before the serial, is
    an aside. "I refuse to go and either cancel" without "or"/"nor" stays
    executable. A negated speech act stays executable. "try to" is not this
    serial.
    """
    if not _has_speech_act_refusal_marker(text):
        return False

    # "neither" contains the letters "either". Only a standalone word counts,
    # and a comma immediately after it is an aside.
    if re.search(r"(?<!\w)either(?!\w)(?!\s*,)", text) is None:
        return False

    if re.search(r"(?<!\w)(?:or|nor)(?!\w)", text) is None:
        return False

    if re.search(
        r"(?<!\w)(?:go(?:ing)?\s+(?:and|ahead|through)|come\s+and|try(?:ing)?\s+)",
        text,
    ) is None:
        return False

    refuse_re, forbid_re, god_re = _speech_act_serial_either_or_res()
    keyword_pattern = _keyword_pattern(keyword)
    for end in _unnegated_speech_act_verb_ends(text):
        if _speech_act_verb_is_god_forbid(text, end):
            pattern = god_re
        elif _speech_act_verb_is_forbid(text, end):
            pattern = forbid_re
        else:
            pattern = refuse_re
        match = pattern.match(text[end:])
        if match is not None and re.search(keyword_pattern, match.group(0)):
            return True

    return False


def _prohibitive_either_or_res() -> tuple[re.Pattern[str], re.Pattern[str]]:
    """Compiled once. The idiom and the either/or tail do not change per keyword."""
    global _PROHIBITIVE_EITHER_OR_IDIOM_RE, _PROHIBITIVE_EITHER_OR_TAIL_RE
    if (
        _PROHIBITIVE_EITHER_OR_IDIOM_RE is not None
        and _PROHIBITIVE_EITHER_OR_TAIL_RE is not None
    ):
        return _PROHIBITIVE_EITHER_OR_IDIOM_RE, _PROHIBITIVE_EITHER_OR_TAIL_RE

    adverb = NEGATION_ADVERB_PATTERN
    determiner = SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN
    conjunct = (
        rf"(?:(?:{NEITHER_NOR_BRIDGE_PATTERN})\s+)?"
        rf"(?:(?:{NEITHER_NOR_NOUN_VERB_PATTERN})\s+)?"
        rf"(?:(?:{determiner})\s+)?"
        rf"(?:{_action_keyword_alternation()})"
        rf"(?:\s+{NEITHER_NOR_OBJECT_TOKEN_PATTERN}){{0,6}}"
    )
    generic = (
        rf"(?:to\s+)?"
        rf"(?:(?:{determiner})\s+)?"
        rf"{NEITHER_NOR_OBJECT_TOKEN_PATTERN}"
        rf"(?:\s+{NEITHER_NOR_OBJECT_TOKEN_PATTERN}){{0,5}}"
    )
    item = rf"(?:{conjunct}|{generic})"
    _PROHIBITIVE_EITHER_OR_IDIOM_RE = re.compile(
        rf"(?<!\w){UNDER_NO_CIRCUMSTANCES_IDIOM_PATTERN}"
    )
    _PROHIBITIVE_EITHER_OR_TAIL_RE = re.compile(
        rf"^{UNDER_NO_CIRCUMSTANCES_INVERSION_PATTERN}"
        rf"(?:\s+ever\b)?"
        rf"{NEGATION_EMPHASIS_PATTERN}"
        rf"(?:\s+{adverb}){{0,2}}"
        rf"(?:\s+{NOT_EITHER_OR_BEFORE_BRIDGE_PATTERN})?"
        rf"(?:\s+{adverb}){{0,2}}"
        rf"\s+either(?!\w)(?!\s*,)"
        rf"(?:\s+{adverb}){{0,2}}\s+"
        rf"{item}"
        rf"(?:\s*,\s+{item})*"
        rf"(?:\s*,?\s+(?:or|nor)(?!\w)(?:\s+{adverb}){{0,2}}\s+{item})+"
    )
    return _PROHIBITIVE_EITHER_OR_IDIOM_RE, _PROHIBITIVE_EITHER_OR_TAIL_RE


def _has_prohibitive_either_or_action_before_keyword(text: str, keyword: str) -> bool:
    """True when a prohibitive idiom scopes over "either ... or/nor ...".

    "Under no circumstances either cancel or book" rules out both actions.
    The shared prohibitive gap does not cross "either". A comma right after
    "either" is an aside. Subject-first and "can"/"could" stay executable.
    "For no reason" is not this idiom; that refusal is
    `_has_for_no_reason_either_or_action_before_keyword`. Bare "Either
    cancel or reschedule" stays a choice.
    """
    if "either" not in text:
        return False

    # "neither" contains the letters "either". Only a standalone word counts,
    # and a comma immediately after it is an aside.
    if re.search(r"(?<!\w)either(?!\w)(?!\s*,)", text) is None:
        return False

    if re.search(r"(?<!\w)(?:or|nor)(?!\w)", text) is None:
        return False

    if not _has_prohibitive_idiom_marker(text):
        return False

    idiom_re, tail_re = _prohibitive_either_or_res()
    keyword_pattern = _keyword_pattern(keyword)
    for idiom in idiom_re.finditer(text):
        match = tail_re.match(text[idiom.end() :])
        if match is not None and re.search(keyword_pattern, match.group(0)):
            return True

    return False


def _prohibitive_serial_either_or_res() -> tuple[re.Pattern[str], re.Pattern[str]]:
    """Compiled once. The idiom anchor and the serial either/or tail do not change per keyword."""
    global _PROHIBITIVE_SERIAL_EITHER_OR_IDIOM_RE, _PROHIBITIVE_SERIAL_EITHER_OR_TAIL_RE
    if (
        _PROHIBITIVE_SERIAL_EITHER_OR_IDIOM_RE is not None
        and _PROHIBITIVE_SERIAL_EITHER_OR_TAIL_RE is not None
    ):
        return (
            _PROHIBITIVE_SERIAL_EITHER_OR_IDIOM_RE,
            _PROHIBITIVE_SERIAL_EITHER_OR_TAIL_RE,
        )

    adverb = NEGATION_ADVERB_PATTERN
    determiner = SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN
    conjunct = (
        rf"(?:(?:{NEITHER_NOR_BRIDGE_PATTERN})\s+)?"
        rf"(?:(?:{NEITHER_NOR_NOUN_VERB_PATTERN})\s+)?"
        rf"(?:(?:{determiner})\s+)?"
        rf"(?:{_action_keyword_alternation()})"
        rf"(?:\s+{NEITHER_NOR_OBJECT_TOKEN_PATTERN}){{0,6}}"
    )
    generic = (
        rf"(?:to\s+)?"
        rf"(?:(?:{determiner})\s+)?"
        rf"{NEITHER_NOR_OBJECT_TOKEN_PATTERN}"
        rf"(?:\s+{NEITHER_NOR_OBJECT_TOKEN_PATTERN}){{0,5}}"
    )
    item = rf"(?:{conjunct}|{generic})"
    _PROHIBITIVE_SERIAL_EITHER_OR_IDIOM_RE = re.compile(
        rf"(?<!\w){UNDER_NO_CIRCUMSTANCES_IDIOM_PATTERN}"
    )
    _PROHIBITIVE_SERIAL_EITHER_OR_TAIL_RE = re.compile(
        rf"^{UNDER_NO_CIRCUMSTANCES_INVERSION_PATTERN}"
        rf"(?:\s+ever\b)?"
        rf"(?:\s+{adverb}){{0,2}}"
        rf"\s+{DARE_SERIAL_EITHER_OR_PATTERN}"
        rf"(?:\s+{adverb}){{0,2}}"
        rf"\s+either(?!\w)(?!\s*,)"
        rf"(?:\s+{adverb}){{0,2}}\s+"
        rf"{item}"
        rf"(?:\s*,\s+{item})*"
        rf"(?:\s*,?\s+(?:or|nor)(?!\w)(?:\s+{adverb}){{0,2}}\s+{item})+"
    )
    return (
        _PROHIBITIVE_SERIAL_EITHER_OR_IDIOM_RE,
        _PROHIBITIVE_SERIAL_EITHER_OR_TAIL_RE,
    )


def _has_prohibitive_serial_either_or_action_before_keyword(
    text: str, keyword: str
) -> bool:
    """True when a prohibitive idiom scopes over a proceed-serial plus "either ... or/nor".

    "Under no circumstances go and either cancel or book" rules out both
    actions. The prohibitive gap does not cross "either", and the prohibitive
    either/or scan does not match because "go and" / "go ahead" / "try and"
    are not its bridge. A comma right after "either", or "please" before the
    serial, is an aside. "Under no circumstances go and either cancel"
    without "or"/"nor" stays executable. Subject-first and "can"/"could"
    stay executable. "For no reason" is not this idiom.
    """
    if "either" not in text:
        return False

    # "neither" contains the letters "either". Only a standalone word counts,
    # and a comma immediately after it is an aside.
    if re.search(r"(?<!\w)either(?!\w)(?!\s*,)", text) is None:
        return False

    if re.search(r"(?<!\w)(?:or|nor)(?!\w)", text) is None:
        return False

    if not _has_prohibitive_idiom_marker(text):
        return False

    if re.search(
        r"(?<!\w)(?:go(?:ing)?\s+(?:and|ahead|through)|come\s+and|try(?:ing)?\s+)",
        text,
    ) is None:
        return False

    idiom_re, tail_re = _prohibitive_serial_either_or_res()
    keyword_pattern = _keyword_pattern(keyword)
    for idiom in idiom_re.finditer(text):
        match = tail_re.match(text[idiom.end() :])
        if match is not None and re.search(keyword_pattern, match.group(0)):
            return True

    return False


def _for_no_reason_either_or_res() -> tuple[re.Pattern[str], re.Pattern[str]]:
    """Compiled once. The idiom anchor and the either/or tail do not change per keyword."""
    global _FOR_NO_REASON_EITHER_OR_IDIOM_RE, _FOR_NO_REASON_EITHER_OR_TAIL_RE
    if (
        _FOR_NO_REASON_EITHER_OR_IDIOM_RE is not None
        and _FOR_NO_REASON_EITHER_OR_TAIL_RE is not None
    ):
        return _FOR_NO_REASON_EITHER_OR_IDIOM_RE, _FOR_NO_REASON_EITHER_OR_TAIL_RE

    adverb = NEGATION_ADVERB_PATTERN
    determiner = SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN
    conjunct = (
        rf"(?:(?:{NEITHER_NOR_BRIDGE_PATTERN})\s+)?"
        rf"(?:(?:{NEITHER_NOR_NOUN_VERB_PATTERN})\s+)?"
        rf"(?:(?:{determiner})\s+)?"
        rf"(?:{_action_keyword_alternation()})"
        rf"(?:\s+{NEITHER_NOR_OBJECT_TOKEN_PATTERN}){{0,6}}"
    )
    generic = (
        rf"(?:to\s+)?"
        rf"(?:(?:{determiner})\s+)?"
        rf"{NEITHER_NOR_OBJECT_TOKEN_PATTERN}"
        rf"(?:\s+{NEITHER_NOR_OBJECT_TOKEN_PATTERN}){{0,5}}"
    )
    item = rf"(?:{conjunct}|{generic})"
    _FOR_NO_REASON_EITHER_OR_IDIOM_RE = re.compile(
        rf"(?<!\w){FOR_NO_REASON_EITHER_OR_IDIOM_PATTERN}"
    )
    _FOR_NO_REASON_EITHER_OR_TAIL_RE = re.compile(
        rf"^{UNDER_NO_CIRCUMSTANCES_INVERSION_PATTERN}"
        rf"(?:\s+ever\b)?"
        rf"{NEGATION_EMPHASIS_PATTERN}"
        rf"(?:\s+{adverb}){{0,2}}"
        rf"(?:\s+{NOT_EITHER_OR_BEFORE_BRIDGE_PATTERN})?"
        rf"(?:\s+{adverb}){{0,2}}"
        rf"\s+either(?!\w)(?!\s*,)"
        rf"(?:\s+{adverb}){{0,2}}\s+"
        rf"{item}"
        rf"(?:\s*,\s+{item})*"
        rf"(?:\s*,?\s+(?:or|nor)(?!\w)(?:\s+{adverb}){{0,2}}\s+{item})+"
    )
    return _FOR_NO_REASON_EITHER_OR_IDIOM_RE, _FOR_NO_REASON_EITHER_OR_TAIL_RE


def _dare_either_or_res() -> tuple[re.Pattern[str], re.Pattern[str]]:
    """Compiled once. The dare head and the either/or tail do not change per keyword."""
    global _DARE_EITHER_OR_HEAD_RE, _DARE_EITHER_OR_TAIL_RE
    if _DARE_EITHER_OR_HEAD_RE is not None and _DARE_EITHER_OR_TAIL_RE is not None:
        return _DARE_EITHER_OR_HEAD_RE, _DARE_EITHER_OR_TAIL_RE

    adverb = NEGATION_ADVERB_PATTERN
    determiner = SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN
    conjunct = (
        rf"(?:(?:{NEITHER_NOR_BRIDGE_PATTERN})\s+)?"
        rf"(?:(?:{NEITHER_NOR_NOUN_VERB_PATTERN})\s+)?"
        rf"(?:(?:{determiner})\s+)?"
        rf"(?:{_action_keyword_alternation()})"
        rf"(?:\s+{NEITHER_NOR_OBJECT_TOKEN_PATTERN}){{0,6}}"
    )
    generic = (
        rf"(?:to\s+)?"
        rf"(?:(?:{determiner})\s+)?"
        rf"{NEITHER_NOR_OBJECT_TOKEN_PATTERN}"
        rf"(?:\s+{NEITHER_NOR_OBJECT_TOKEN_PATTERN}){{0,5}}"
    )
    item = rf"(?:{conjunct}|{generic})"
    _DARE_EITHER_OR_HEAD_RE = re.compile(rf"(?<!\w){DARE_REFUSAL_HEAD_PATTERN}")
    _DARE_EITHER_OR_TAIL_RE = re.compile(
        rf"^(?:\s+{adverb}){{0,2}}"
        rf"(?:\s+{NOT_EITHER_OR_BEFORE_BRIDGE_PATTERN})?"
        rf"(?:\s+{adverb}){{0,2}}"
        rf"\s+either(?!\w)(?!\s*,)"
        rf"(?:\s+{adverb}){{0,2}}\s+"
        rf"{item}"
        rf"(?:\s*,\s+{item})*"
        rf"(?:\s*,?\s+(?:or|nor)(?!\w)(?:\s+{adverb}){{0,2}}\s+{item})+"
    )
    return _DARE_EITHER_OR_HEAD_RE, _DARE_EITHER_OR_TAIL_RE


def _has_dare_either_or_action_before_keyword(text: str, keyword: str) -> bool:
    """True when a dare refusal scopes over "either ... or/nor ...".

    "Don't you dare either cancel or book" rules out both actions. The dare
    gap does not cross "either", and the not-either-or scan does not match
    because "dare" sits between the negation and "either". A comma right
    after "either", or "please" before "either", is an aside. "daren't" is
    not this scan. Bare "Either cancel or reschedule" stays a choice.
    """
    if "dare" not in text or "either" not in text:
        return False

    # "neither" contains the letters "either". Only a standalone word counts,
    # and a comma immediately after it is an aside. "daren't" contains the
    # letters "dare" and is the not-either-or scan, not this one.
    if re.search(r"(?<!\w)either(?!\w)(?!\s*,)", text) is None:
        return False

    if re.search(r"(?<!\w)(?:or|nor)(?!\w)", text) is None:
        return False

    if re.search(r"(?<!\w)dare(?!\w)", text) is None:
        return False

    head_re, tail_re = _dare_either_or_res()
    keyword_pattern = _keyword_pattern(keyword)
    for head in head_re.finditer(text):
        match = tail_re.match(text[head.end() :])
        if match is not None and re.search(keyword_pattern, match.group(0)):
            return True

    return False


def _dare_serial_either_or_res() -> tuple[re.Pattern[str], re.Pattern[str]]:
    """Compiled once. The dare head and the serial either/or tail do not change per keyword."""
    global _DARE_SERIAL_EITHER_OR_HEAD_RE, _DARE_SERIAL_EITHER_OR_TAIL_RE
    if (
        _DARE_SERIAL_EITHER_OR_HEAD_RE is not None
        and _DARE_SERIAL_EITHER_OR_TAIL_RE is not None
    ):
        return _DARE_SERIAL_EITHER_OR_HEAD_RE, _DARE_SERIAL_EITHER_OR_TAIL_RE

    adverb = NEGATION_ADVERB_PATTERN
    determiner = SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN
    conjunct = (
        rf"(?:(?:{NEITHER_NOR_BRIDGE_PATTERN})\s+)?"
        rf"(?:(?:{NEITHER_NOR_NOUN_VERB_PATTERN})\s+)?"
        rf"(?:(?:{determiner})\s+)?"
        rf"(?:{_action_keyword_alternation()})"
        rf"(?:\s+{NEITHER_NOR_OBJECT_TOKEN_PATTERN}){{0,6}}"
    )
    generic = (
        rf"(?:to\s+)?"
        rf"(?:(?:{determiner})\s+)?"
        rf"{NEITHER_NOR_OBJECT_TOKEN_PATTERN}"
        rf"(?:\s+{NEITHER_NOR_OBJECT_TOKEN_PATTERN}){{0,5}}"
    )
    item = rf"(?:{conjunct}|{generic})"
    _DARE_SERIAL_EITHER_OR_HEAD_RE = re.compile(
        rf"(?<!\w){DARE_REFUSAL_HEAD_PATTERN}"
    )
    _DARE_SERIAL_EITHER_OR_TAIL_RE = re.compile(
        rf"^(?:\s+{adverb}){{0,2}}"
        rf"\s+{DARE_SERIAL_EITHER_OR_PATTERN}"
        rf"(?:\s+{adverb}){{0,2}}"
        rf"\s+either(?!\w)(?!\s*,)"
        rf"(?:\s+{adverb}){{0,2}}\s+"
        rf"{item}"
        rf"(?:\s*,\s+{item})*"
        rf"(?:\s*,?\s+(?:or|nor)(?!\w)(?:\s+{adverb}){{0,2}}\s+{item})+"
    )
    return _DARE_SERIAL_EITHER_OR_HEAD_RE, _DARE_SERIAL_EITHER_OR_TAIL_RE


def _has_dare_serial_either_or_action_before_keyword(text: str, keyword: str) -> bool:
    """True when a dare refusal scopes over a proceed-serial plus "either ... or/nor".

    "Don't you dare go and either cancel or book" rules out both actions.
    The dare gap does not cross "either", and the dare either/or scan does
    not match because "go and" / "go ahead" / "try and" are not its bridge.
    A comma right after "either", or "please" before the serial, is an aside.
    "Don't you dare go and either cancel" without "or"/"nor" stays executable.
    """
    if "dare" not in text or "either" not in text:
        return False

    # "neither" contains the letters "either". Only a standalone word counts,
    # and a comma immediately after it is an aside. "daren't" contains the
    # letters "dare" and is not this head.
    if re.search(r"(?<!\w)either(?!\w)(?!\s*,)", text) is None:
        return False

    if re.search(r"(?<!\w)(?:or|nor)(?!\w)", text) is None:
        return False

    if re.search(r"(?<!\w)dare(?!\w)", text) is None:
        return False

    if re.search(
        r"(?<!\w)(?:go(?:ing)?\s+(?:and|ahead|through)|come\s+and|try(?:ing)?\s+)",
        text,
    ) is None:
        return False

    head_re, tail_re = _dare_serial_either_or_res()
    keyword_pattern = _keyword_pattern(keyword)
    for head in head_re.finditer(text):
        match = tail_re.match(text[head.end() :])
        if match is not None and re.search(keyword_pattern, match.group(0)):
            return True

    return False


def _has_for_no_reason_either_or_action_before_keyword(text: str, keyword: str) -> bool:
    """True when "for no reason" scopes over "either ... or/nor ...".

    "For no reason either cancel or book" rules out both actions. The
    for-no-reason gap does not cross "either". A comma right after "either"
    is an aside. Clause-final and parenthetical "for no reason" stay
    affirmative. Subject-first and "can"/"could" stay executable. This is
    not the prohibitive either/or scan. "go and" / "go ahead" / "try and"
    are the for-no-reason serial either/or scan, not this one.
    """
    if "either" not in text or "for no reason" not in text:
        return False

    # "neither" contains the letters "either". Only a standalone word counts,
    # and a comma immediately after it is an aside.
    if re.search(r"(?<!\w)either(?!\w)(?!\s*,)", text) is None:
        return False

    if re.search(r"(?<!\w)(?:or|nor)(?!\w)", text) is None:
        return False

    idiom_re, tail_re = _for_no_reason_either_or_res()
    keyword_pattern = _keyword_pattern(keyword)
    for idiom in idiom_re.finditer(text):
        match = tail_re.match(text[idiom.end() :])
        if match is not None and re.search(keyword_pattern, match.group(0)):
            return True

    return False


def _for_no_reason_serial_either_or_res() -> tuple[re.Pattern[str], re.Pattern[str]]:
    """Compiled once. The idiom anchor and the serial either/or tail do not change per keyword."""
    global _FOR_NO_REASON_SERIAL_EITHER_OR_IDIOM_RE, _FOR_NO_REASON_SERIAL_EITHER_OR_TAIL_RE
    if (
        _FOR_NO_REASON_SERIAL_EITHER_OR_IDIOM_RE is not None
        and _FOR_NO_REASON_SERIAL_EITHER_OR_TAIL_RE is not None
    ):
        return (
            _FOR_NO_REASON_SERIAL_EITHER_OR_IDIOM_RE,
            _FOR_NO_REASON_SERIAL_EITHER_OR_TAIL_RE,
        )

    adverb = NEGATION_ADVERB_PATTERN
    determiner = SPEECH_ACT_NOUN_OBJECT_DETERMINER_PATTERN
    conjunct = (
        rf"(?:(?:{NEITHER_NOR_BRIDGE_PATTERN})\s+)?"
        rf"(?:(?:{NEITHER_NOR_NOUN_VERB_PATTERN})\s+)?"
        rf"(?:(?:{determiner})\s+)?"
        rf"(?:{_action_keyword_alternation()})"
        rf"(?:\s+{NEITHER_NOR_OBJECT_TOKEN_PATTERN}){{0,6}}"
    )
    generic = (
        rf"(?:to\s+)?"
        rf"(?:(?:{determiner})\s+)?"
        rf"{NEITHER_NOR_OBJECT_TOKEN_PATTERN}"
        rf"(?:\s+{NEITHER_NOR_OBJECT_TOKEN_PATTERN}){{0,5}}"
    )
    item = rf"(?:{conjunct}|{generic})"
    _FOR_NO_REASON_SERIAL_EITHER_OR_IDIOM_RE = re.compile(
        rf"(?<!\w){FOR_NO_REASON_EITHER_OR_IDIOM_PATTERN}"
    )
    _FOR_NO_REASON_SERIAL_EITHER_OR_TAIL_RE = re.compile(
        rf"^{UNDER_NO_CIRCUMSTANCES_INVERSION_PATTERN}"
        rf"(?:\s+ever\b)?"
        rf"(?:\s+{adverb}){{0,2}}"
        rf"\s+{DARE_SERIAL_EITHER_OR_PATTERN}"
        rf"(?:\s+{adverb}){{0,2}}"
        rf"\s+either(?!\w)(?!\s*,)"
        rf"(?:\s+{adverb}){{0,2}}\s+"
        rf"{item}"
        rf"(?:\s*,\s+{item})*"
        rf"(?:\s*,?\s+(?:or|nor)(?!\w)(?:\s+{adverb}){{0,2}}\s+{item})+"
    )
    return (
        _FOR_NO_REASON_SERIAL_EITHER_OR_IDIOM_RE,
        _FOR_NO_REASON_SERIAL_EITHER_OR_TAIL_RE,
    )


def _has_for_no_reason_serial_either_or_action_before_keyword(
    text: str, keyword: str
) -> bool:
    """True when "for no reason" scopes over a proceed-serial plus "either ... or/nor".

    "For no reason go and either cancel or book" rules out both actions. The
    for-no-reason gap does not cross "either", and the for-no-reason either/or
    scan does not match because "go and" / "go ahead" / "try and" are not its
    bridge. A comma right after "either", or "please" before the serial, is an
    aside. "For no reason go and either cancel" without "or"/"nor" stays
    executable. Subject-first and "can"/"could" stay executable. Clause-final
    and parenthetical "for no reason" stay affirmative. "Under no
    circumstances" is not this idiom.
    """
    if "either" not in text or "for no reason" not in text:
        return False

    # "neither" contains the letters "either". Only a standalone word counts,
    # and a comma immediately after it is an aside. "reasons" contains
    # "reason" and is not this idiom.
    if re.search(r"(?<!\w)either(?!\w)(?!\s*,)", text) is None:
        return False

    if re.search(r"(?<!\w)(?:or|nor)(?!\w)", text) is None:
        return False

    if re.search(
        r"(?<!\w)(?:go(?:ing)?\s+(?:and|ahead|through)|come\s+and|try(?:ing)?\s+)",
        text,
    ) is None:
        return False

    idiom_re, tail_re = _for_no_reason_serial_either_or_res()
    keyword_pattern = _keyword_pattern(keyword)
    for idiom in idiom_re.finditer(text):
        match = tail_re.match(text[idiom.end() :])
        if match is not None and re.search(keyword_pattern, match.group(0)):
            return True

    return False


def _has_negation_before_keyword(text: str, keyword: str) -> bool:
    if _has_out_of_the_question_refusal(text, keyword):
        return True

    if _has_for_the_world_inversion_before_keyword(text, keyword):
        return True

    if _has_for_a_moment_inversion_before_keyword(text, keyword):
        return True

    if _has_on_your_life_inversion_before_keyword(text, keyword):
        return True

    if _has_in_a_million_years_inversion_before_keyword(text, keyword):
        return True

    if _has_in_this_lifetime_inversion_before_keyword(text, keyword):
        return True

    if _has_for_a_second_inversion_before_keyword(text, keyword):
        return True

    if _has_for_love_or_money_inversion_before_keyword(text, keyword):
        return True

    if _has_for_a_minute_inversion_before_keyword(text, keyword):
        return True

    if _has_on_my_watch_inversion_before_keyword(text, keyword):
        return True

    if _has_for_all_the_tea_in_china_inversion_before_keyword(text, keyword):
        return True

    if _has_by_a_long_shot_inversion_before_keyword(text, keyword):
        return True

    if _has_in_your_wildest_dreams_inversion_before_keyword(text, keyword):
        return True

    if _has_not_a_chance_inversion_before_keyword(text, keyword):
        return True

    if _has_like_hell_inversion_before_keyword(text, keyword):
        return True

    if _has_no_way_in_hell_inversion_before_keyword(text, keyword):
        return True

    if _has_no_way_on_earth_inversion_before_keyword(text, keyword):
        return True

    if _has_no_way_on_this_earth_inversion_before_keyword(text, keyword):
        return True

    if _has_no_way_on_the_earth_inversion_before_keyword(text, keyword):
        return True

    if _has_no_way_on_gods_earth_inversion_before_keyword(text, keyword):
        return True

    if _has_no_way_on_gods_green_earth_inversion_before_keyword(text, keyword):
        return True

    if _has_no_way_on_gods_good_green_earth_inversion_before_keyword(text, keyword):
        return True

    if _has_no_way_in_the_world_inversion_before_keyword(text, keyword):
        return True

    if _has_no_way_in_this_world_inversion_before_keyword(text, keyword):
        return True

    if _has_no_way_inversion_before_keyword(text, keyword):
        return True

    if _has_negative_auxiliary_inversion_before_keyword(text, keyword):
        return True

    if _has_neither_nor_action_before_keyword(text, keyword):
        return True

    if _has_not_either_or_action_before_keyword(text, keyword):
        return True

    if _has_speech_act_either_or_action_before_keyword(text, keyword):
        return True

    if _has_speech_act_serial_either_or_action_before_keyword(text, keyword):
        return True

    if _has_prohibitive_either_or_action_before_keyword(text, keyword):
        return True

    if _has_prohibitive_serial_either_or_action_before_keyword(text, keyword):
        return True

    if _has_for_no_reason_either_or_action_before_keyword(text, keyword):
        return True

    if _has_for_no_reason_serial_either_or_action_before_keyword(text, keyword):
        return True

    if _has_dare_either_or_action_before_keyword(text, keyword):
        return True

    if _has_dare_serial_either_or_action_before_keyword(text, keyword):
        return True

    if _has_dare_refusal_before_keyword(text, keyword):
        return True

    if _has_negated_belief_before_keyword(text, keyword):
        return True

    if _has_negated_direct_object_before_keyword(text, keyword):
        return True

    if re.search(
        rf"(?<!\w){NEGATION_PREFIX_PATTERN}"
        rf"{NEGATION_TARGET_GAP_PATTERN}\s+{_keyword_pattern(keyword)}",
        text,
    ):
        return True

    if _has_no_intent_noun_before_keyword(text, keyword):
        return True

    if _has_speech_act_refusal_before_keyword(text, keyword):
        return True

    if _has_under_no_circumstances_before_keyword(text, keyword):
        return True

    return False


def _has_negated_conjunction(
    text: str,
    keyword: str,
    previous_keywords: Iterable[str],
    conjunction_pattern: str,
) -> bool:
    if _has_dare_refusal_conjunction(
        text,
        keyword,
        previous_keywords,
        conjunction_pattern,
    ):
        return True

    if _has_under_no_circumstances_conjunction(
        text,
        keyword,
        previous_keywords,
        conjunction_pattern,
    ):
        return True

    if _has_speech_act_refused_conjunction(
        text,
        keyword,
        previous_keywords,
        conjunction_pattern,
    ):
        return True

    for previous_keyword in previous_keywords:
        if previous_keyword == keyword:
            continue

        if re.search(
            rf"(?<!\w){NEGATION_PREFIX_PATTERN}"
            rf"{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{_keyword_pattern(previous_keyword)}"
            rf"{conjunction_pattern}{_keyword_pattern(keyword)}",
            text,
        ):
            return True

        if re.search(
            rf"(?<!\w){NEGATION_PREFIX_PATTERN}"
            rf"{NEGATION_TARGET_GAP_PATTERN}\s+"
            rf"{_keyword_pattern(previous_keyword)}"
            rf"{NEGATED_OBJECT_GAP_PATTERN}"
            rf"{conjunction_pattern}"
            rf"{_keyword_pattern(keyword)}",
            text,
        ):
            return True

    return False


def _has_negated_action_list(text: str, keyword: str) -> bool:
    if _has_dare_refusal_action_list(text, keyword):
        return True

    if _has_under_no_circumstances_action_list(text, keyword):
        return True

    if _has_speech_act_refused_action_list(text, keyword):
        return True

    action_keyword_pattern = rf"(?:{_action_keyword_alternation()})"
    list_tail_patterns = _serial_action_list_tail_patterns(action_keyword_pattern)

    for previous_keyword in _action_keywords():
        if previous_keyword == keyword:
            continue

        for list_tail_pattern in list_tail_patterns:
            for match in re.finditer(
                rf"(?<!\w){NEGATION_PREFIX_PATTERN}"
                rf"{NEGATION_TARGET_GAP_PATTERN}\s+"
                rf"{_keyword_pattern(previous_keyword)}"
                rf"(?P<tail>{list_tail_pattern})",
                text,
            ):
                if re.search(_keyword_pattern(keyword), match.group("tail")):
                    return True

    return False


def _has_explicit_negated_intent(text: str, intent: str) -> bool:
    for keyword in INTENT_KEYWORDS[intent]:
        if keyword in IMPLIED_INTENT_KEYWORDS.get(intent, set()):
            continue

        if _has_negation_before_keyword(text, keyword):
            return True

        if _has_negated_conjunction(
            text,
            keyword,
            INTENT_KEYWORDS[intent],
            SAME_INTENT_CONJUNCTION_PATTERN,
        ):
            return True

        if _has_negated_conjunction(
            text,
            keyword,
            _action_keywords(),
            ACTION_CHOICE_CONJUNCTION_PATTERN,
        ):
            return True

        if _has_negated_action_list(text, keyword):
            return True

        if re.search(
            rf"(?<!\w)(?:no|not\s+a|not\s+an)\s+{_keyword_pattern(keyword)}",
            text,
        ):
            return True

    return False


def _is_negated_keyword(text: str, intent: str, keyword: str) -> bool:
    if intent not in NEGATION_AWARE_INTENTS:
        return False

    if (
        keyword in IMPLIED_INTENT_KEYWORDS.get(intent, set())
        and _has_explicit_negated_intent(text, intent)
    ):
        return True

    if _has_negation_before_keyword(text, keyword):
        return True

    if _has_negated_conjunction(
        text,
        keyword,
        INTENT_KEYWORDS[intent],
        SAME_INTENT_CONJUNCTION_PATTERN,
    ):
        return True

    if _has_negated_conjunction(
        text,
        keyword,
        _action_keywords(),
        ACTION_CHOICE_CONJUNCTION_PATTERN,
    ):
        return True

    if _has_negated_action_list(text, keyword):
        return True

    if re.search(
        rf"(?<!\w)(?:no|not\s+a|not\s+an)\s+{_keyword_pattern(keyword)}",
        text,
    ):
        return True

    return False


# Same-keyword repeats are scored per occurrence. A negated or informational
# first mention must not hide a later live request, e.g. "I couldn't cancel,
# please cancel" or "How do I cancel? Please cancel my appointment".
# The last decisive occurrence wins, so a later retraction such as
# "Please cancel. Don't cancel." stays no_action.
# The same last-decisive rule applies across synonyms of one intent, so
# "Please cancel. Don't call off." also stays no_action. Implied keywords
# such as "new appointment" stay out of that scan: their negation is derived
# from the explicit synonyms, and a later implied mention must not hide a
# live "please book".
# The mask is outside the gap-token charset so a delegated/operational scan
# cannot skip the masked mention and treat the later request as negated.
KEYWORD_OCCURRENCE_MASK = "@@@"


def _keyword_occurrence_spans(text: str, keyword: str) -> tuple[tuple[int, int], ...]:
    return tuple(
        (match.start(), match.end())
        for match in re.finditer(_keyword_pattern(keyword), text)
    )


def _text_with_other_keyword_occurrences_masked(
    text: str,
    keyword: str,
    keep_start: int,
    keep_end: int,
) -> str:
    parts: list[str] = []
    last = 0
    for start, end in _keyword_occurrence_spans(text, keyword):
        parts.append(text[last:start])
        if start == keep_start and end == keep_end:
            parts.append(text[start:end])
        else:
            parts.append(KEYWORD_OCCURRENCE_MASK)
        last = end
    parts.append(text[last:])
    return "".join(parts)


def _last_decisive_keyword_occurrence_is_live(
    text: str, intent: str, keyword: str
) -> bool | None:
    """Return True/False for the last live/negated mention, or None if none decide."""
    spans = _keyword_occurrence_spans(text, keyword)
    if not spans:
        return None

    if len(spans) == 1:
        if _is_ignored_keyword_context(text, intent, keyword):
            return None
        return not _is_negated_keyword(text, intent, keyword)

    last_is_live: bool | None = None
    for start, end in spans:
        masked = _text_with_other_keyword_occurrences_masked(
            text, keyword, start, end
        )
        if _is_ignored_keyword_context(masked, intent, keyword):
            continue
        last_is_live = not _is_negated_keyword(masked, intent, keyword)
    return last_is_live


def _keyword_has_live_occurrence(text: str, intent: str, keyword: str) -> bool:
    return _last_decisive_keyword_occurrence_is_live(text, intent, keyword) is True


def _keyword_has_only_negated_occurrences(text: str, intent: str, keyword: str) -> bool:
    return _last_decisive_keyword_occurrence_is_live(text, intent, keyword) is False


def _scored_intent_keywords(intent: str, keywords: Iterable[str]) -> tuple[str, ...]:
    implied = IMPLIED_INTENT_KEYWORDS.get(intent, set())
    return tuple(keyword for keyword in keywords if keyword not in implied)


def _intent_occurrence_spans(
    text: str, intent: str, keywords: Iterable[str]
) -> tuple[tuple[int, int, str], ...]:
    spans: list[tuple[int, int, str]] = []
    for keyword in _scored_intent_keywords(intent, keywords):
        for start, end in _keyword_occurrence_spans(text, keyword):
            spans.append((start, end, keyword))
    spans.sort(key=lambda item: item[0])
    return tuple(spans)


def _last_decisive_intent_occurrence_is_live(
    text: str, intent: str, keywords: Iterable[str]
) -> bool | None:
    """Return True/False for the last live/negated synonym, or None if none decide."""
    last_is_live: bool | None = None
    for start, end, keyword in _intent_occurrence_spans(text, intent, keywords):
        masked = _text_with_other_keyword_occurrences_masked(
            text, keyword, start, end
        )
        if _is_ignored_keyword_context(masked, intent, keyword):
            continue
        last_is_live = not _is_negated_keyword(masked, intent, keyword)
    return last_is_live


def _intent_retracted_by_later_synonym(
    text: str, intent: str, keywords: Iterable[str]
) -> bool:
    present = tuple(
        keyword
        for keyword in _scored_intent_keywords(intent, keywords)
        if _keyword_occurrence_spans(text, keyword)
    )
    if len(present) < 2:
        return False
    return _last_decisive_intent_occurrence_is_live(text, intent, keywords) is False


def _count_keyword_hits(text: str, intent: str, keywords: Iterable[str]) -> int:
    hits = 0
    for keyword in keywords:
        if intent == "cancel" and keyword in IMPLIED_CANCEL_KEYWORDS:
            continue

        if _keyword_has_live_occurrence(text, intent, keyword):
            hits += 1
    if hits and _intent_retracted_by_later_synonym(text, intent, keywords):
        return 0
    return hits


def _count_negated_keyword_hits(text: str, intent: str, keywords: Iterable[str]) -> int:
    return sum(
        1
        for keyword in keywords
        if _keyword_has_only_negated_occurrences(text, intent, keyword)
    )


def route_intent(text: str) -> tuple[str, str]:
    """Classify intent by keyword matching without using an LLM."""
    normalized = _normalize_route_text(text)
    if not normalized:
        return "no_action", "No content provided; no action selected."

    scores = {
        intent: _count_keyword_hits(normalized, intent, keywords)
        for intent, keywords in INTENT_KEYWORDS.items()
    }

    max_score = max(scores.values())
    if max_score == 0:
        # Negated-hit scans are unused once any live action is scored. Running
        # them anyway recompiles huge keyword-specific regexes and can stall
        # /chat for many seconds on ordinary requests such as
        # "I cannot make it tomorrow, please reschedule".
        negated_scores = {
            intent: _count_negated_keyword_hits(normalized, intent, keywords)
            for intent, keywords in INTENT_KEYWORDS.items()
        }
        if any(negated_scores.values()):
            return "no_action", "Only negated action keyword(s) found; no action selected."

        return "no_action", "No action keywords found; no action selected."

    # Prefer rescheduling in mixed-intent messages to avoid destructive cancels.
    for intent in ("reschedule", "cancel", "schedule"):
        if scores[intent] == max_score:
            return intent, f"Matched {max_score} keyword(s) for intent '{intent}'."

    return "schedule", "Fallback to schedule."
