"""Sesame's joke and riddle book.

Small AI models keep telling the same three jokes. So each turn the model is
offered a few jokes it hasn't told yet (it can also make up its own), and the
ones it tells are crossed off until the book has been used up.

All clean, classic children's jokes. Add your family's favourites!
"""

from __future__ import annotations

import difflib
import random
import re

JOKES = [
    ("Why did the robot go on holiday?", "It needed to recharge its batteries!"),
    ("What is a robot's favourite snack?", "Micro-chips!"),
    ("Why did the robot go back to school?", "Its skills were getting a little rusty!"),
    ("What kind of music do robots like?", "Heavy metal!"),
    ("Why are robots never scared?", "They have nerves of steel!"),
    ("Why was the robot so tired after its road trip?", "It had a hard drive!"),
    ("Why did the computer go to the doctor?", "It had a virus!"),
    ("Why did the robot cross the road?", "Because a chicken programmed it!"),
    ("Why was the maths book sad?", "It had too many problems."),
    ("What do you call a bear with no teeth?", "A gummy bear!"),
    ("Why did the cookie go to the doctor?", "Because it was feeling crummy!"),
    ("What do you call a sleeping dinosaur?", "A dino-snore!"),
    ("What do you call cheese that isn't yours?", "Nacho cheese!"),
    ("Why did the banana go to the doctor?", "It wasn't peeling well!"),
    ("What did the ocean say to the beach?", "Nothing, it just waved!"),
    ("Why do bees have sticky hair?", "Because they use honeycombs!"),
    ("What do you call a dog magician?", "A labracadabrador!"),
    ("How do you make an octopus laugh?", "With ten-tickles!"),
    ("Why did the scarecrow win a prize?", "Because he was outstanding in his field!"),
    ("What do elves learn at school?", "The elf-abet!"),
    ("Why did the teddy bear say no to dessert?", "Because she was already stuffed!"),
    ("What do you call a train carrying bubblegum?", "A chew-chew train!"),
    ("Why are fish so clever?", "Because they live in schools!"),
    ("What did one plate say to the other plate?", "Dinner is on me!"),
    ("What kind of tree fits in your hand?", "A palm tree!"),
    ("How do you talk to a giant?", "You use big words!"),
    ("What do you call a pig that does karate?", "A pork chop!"),
    ("Why don't eggs tell jokes?", "They would crack each other up!"),
    ("Why did the golfer bring two pairs of trousers?", "In case he got a hole in one!"),
    ("Why was the broom late?", "It over-swept!"),
    ("What do you call a funny mountain?", "Hill-arious!"),
    ("What do frogs order at restaurants?", "French flies!"),
    ("Why did the bicycle fall over?", "Because it was two-tired!"),
    ("What do clouds wear under their clothes?", "Thunderwear!"),
    ("Why couldn't the pony sing?", "Because she was a little hoarse!"),
    ("What did the zero say to the eight?", "Nice belt!"),
    ("What is orange and sounds like a parrot?", "A carrot!"),
    ("Why do cows wear bells?", "Because their horns don't work!"),
    ("What do you call a sheep with no legs?", "A cloud!"),
    ("What do you call a snowman in summer?", "A puddle!"),
    ("Why did the kid bring a ladder to school?", "Because she wanted to go to high school!"),
    ("What do you call a dinosaur with a big vocabulary?", "A thesaurus!"),
    ("What is a cat's favourite colour?", "Purr-ple!"),
    ("Why did the tomato turn red?", "Because it saw the salad dressing!"),
    ("What do you call a lazy kangaroo?", "A pouch potato!"),
    ("How does the moon cut its hair?", "Eclipse it!"),
    ("What do you get when you cross a snake and a pie?", "A pie-thon!"),
    ("Why did the owl invite all its friends over?", "Because it didn't want to be owl by itself!"),
    ("What do you call a duck that gets all A's?", "A wise quacker!"),
    ("Why can't a leopard play hide and seek?", "Because he's always spotted!"),
    ("What sound do porcupines make when they hug?", "Ouch!"),
    ("Where do pencils go on holiday?", "Pencil-vania!"),
    ("What did the big flower say to the little flower?", "Hi, bud!"),
    ("What has four wheels and flies?", "A rubbish truck!"),
    ("What did the little corn say to the mama corn?", "Where is pop corn?"),
]

RIDDLES = [
    ("What has hands but can't clap?", "A clock!"),
    ("What has to be broken before you can use it?", "An egg!"),
    ("What gets wetter the more it dries?", "A towel!"),
    ("What has a neck but no head?", "A bottle!"),
    ("What goes up but never comes down?", "Your age!"),
    ("What has lots of keys but can't open a single door?", "A piano!"),
    ("What can you catch but not throw?", "A cold!"),
    ("What has one eye but can't see?", "A needle!"),
    ("What is full of holes but still holds water?", "A sponge!"),
    ("What has legs but doesn't walk?", "A table!"),
    ("What has teeth but can't bite?", "A comb!"),
    ("What can travel around the world while staying in a corner?", "A stamp!"),
    ("What has a thumb and four fingers but isn't alive?", "A glove!"),
    ("Which building has the most stories?", "A library!"),
    ("What has words but never speaks?", "A book!"),
    ("What belongs to you, but other people use it more than you?", "Your name!"),
    ("What kind of room has no doors or windows?", "A mushroom!"),
    ("What has four legs in the morning and stays in the kitchen all day?", "A chair!"),
    ("What can you hold without ever touching it?", "Your breath!"),
    ("What has a bottom at the top?", "Your legs!"),
    ("What is always in front of you but can't be seen?", "The future!"),
    ("What comes down but never goes up?", "Rain!"),
]


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", text.lower()).strip()


class JokeBook:
    def __init__(self, jokes=JOKES, riddles=RIDDLES, rng=None):
        self.rng = rng or random.Random()
        self.books = {"joke": list(jokes), "riddle": list(riddles)}
        self.told = {"joke": set(), "riddle": set()}

    def offer(self, kind: str, n: int) -> list[tuple[str, str]]:
        """n items not told yet (starts the book again once all are told)."""
        book = self.books[kind]
        fresh = [i for i in range(len(book)) if i not in self.told[kind]]
        if len(fresh) < n:
            self.told[kind].clear()
            fresh = list(range(len(book)))
        return [book[i] for i in self.rng.sample(fresh, min(n, len(fresh)))]

    def mark_told(self, kind: str, setup: str, punchline: str) -> bool:
        """Cross off the item the model told, if it came from the book."""
        if kind not in self.books:
            return False
        said = _norm(setup + " " + punchline)
        for i, (s, p) in enumerate(self.books[kind]):
            if _norm(p) and _norm(p) in said and difflib.SequenceMatcher(None, _norm(s), _norm(setup)).ratio() > 0.6:
                self.told[kind].add(i)
                return True
        return False
